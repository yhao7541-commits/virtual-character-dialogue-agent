"""Agent orchestrator backed by the minimal LangGraph chat graph."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from app.agent.conversation_store import insert_message, update_message_metadata, upsert_conversation
from app.agent.conversation_summary import update_conversation_summary
from app.agent.graph import build_agent_graph
from app.agent.nodes import (
    RECENT_HISTORY_TURNS,
    build_prompt_node,
    create_call_llm_node,
    create_rag_search_node,
    create_route_rag_node,
    load_context_node,
    load_memory_context_node,
    route_after_rag_decision,
    safety_node,
    _memory_trace_status,
)
from app.agent.state import AgentState
from app.agent.safety_policy import evaluate_user_input
from app.api.schemas import ChatResponse
from app.core.config import Settings, get_settings
from app.llm.embedding_client import BaseEmbeddingClient, create_embedding_client
from app.llm.llm_client import BaseLLMClient, create_llm_client, create_memory_llm_client
from app.memory.memory_writer import write_from_turn
from app.rag.mcp_adapter import create_rag_adapter
from app.rag.rag_adapter import RAGAdapter

_AUTO_RAG_ADAPTER = object()


class AgentGraph(Protocol):
    async def ainvoke(self, state: AgentState) -> Mapping[str, Any]:
        """Run the graph for one agent state."""


class BackgroundTaskScheduler(Protocol):
    def schedule(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Schedule a best-effort task after the chat response is ready."""


class AsyncioBackgroundScheduler:
    def schedule(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            func(*args, **kwargs)
            return
        loop.create_task(asyncio.to_thread(func, *args, **kwargs))


class AgentOrchestrator:
    def __init__(
        self,
        *,
        llm_client: BaseLLMClient | None = None,
        memory_llm_client: BaseLLMClient | None = None,
        memory_embedding_client: BaseEmbeddingClient | None = None,
        rag_adapter: RAGAdapter | None | object = _AUTO_RAG_ADAPTER,
        graph: AgentGraph | None = None,
        settings: Settings | None = None,
        background_scheduler: BackgroundTaskScheduler | None = None,
        character_manager: Any | None = None,
    ) -> None:
        resolved_settings = settings or get_settings()
        self.llm_client = llm_client or create_llm_client(resolved_settings)
        self.memory_enabled = resolved_settings.memory_enabled
        self.memory_llm_client = memory_llm_client or create_memory_llm_client(
            resolved_settings,
            self.llm_client,
        )
        self.memory_embedding_client = memory_embedding_client or create_embedding_client(
            resolved_settings,
        )
        self.rag_adapter = (
            create_rag_adapter(resolved_settings)
            if rag_adapter is _AUTO_RAG_ADAPTER
            else rag_adapter
        )
        self.background_scheduler = background_scheduler or AsyncioBackgroundScheduler()
        self.character_manager = character_manager
        self._post_reply_tasks_enabled = graph is None
        self.graph = graph or build_agent_graph(
            nodes={
                "load_context": load_context_node,
                "load_memory": load_memory_context_node,
                "route_rag": create_route_rag_node(self.llm_client),
                "rag_search": create_rag_search_node(
                    self.rag_adapter,
                    resolved_settings.rag_collection,
                ),
                "build_prompt": build_prompt_node,
                "call_llm": create_call_llm_node(
                    self.llm_client,
                    self.rag_adapter,
                    resolved_settings.rag_collection,
                ),
                "safety": safety_node,
            },
            edges=[
                ("initialize", "load_context"),
                ("load_context", "load_memory"),
                ("load_memory", "route_rag"),
                ("rag_search", "build_prompt"),
                ("build_prompt", "call_llm"),
                ("call_llm", "safety"),
                ("safety", "finalize"),
            ],
            conditional_edges={
                "route_rag": (
                    route_after_rag_decision,
                    {"rag_search": "rag_search", "call_llm": "build_prompt"},
                )
            },
        )

    async def chat(
        self,
        *,
        user_id: str,
        character_id: str,
        conversation_id: str,
        message: str,
    ) -> dict[str, Any]:
        message = _required_chat_string(message, "message")
        initial_state: AgentState = {
            "user_id": user_id,
            "character_id": character_id,
            "conversation_id": conversation_id,
            "message": message,
            "memory_enabled": self.memory_enabled,
            "memory_embedding_client": self.memory_embedding_client,
            "character_manager": self.character_manager,
        }

        safety_decision = evaluate_user_input(message)
        if safety_decision is None:
            final_state = dict(await self.graph.ainvoke(initial_state))
        else:
            final_state = {
                "reply": safety_decision["response"],
                "rag_used": False,
                "rag_chunks": [],
                "memory_updates": {},
                "trace": [
                    {
                        "skill": "safety.input",
                        "status": "ok",
                        "latency_ms": 0,
                        "summary": {
                            "blocked": True,
                            "category": safety_decision["category"],
                        },
                    }
                ],
            }

        reply = _required_graph_reply(final_state)
        persistence = _persist_turn(initial_state, reply, final_state)
        response = _build_response(reply, final_state)
        response_metadata = {
            "trace": response["trace"],
            "rag_chunks": response["rag_chunks"],
            "memory_updates": response["memory_updates"],
        }
        update_message_metadata(conversation_id, persistence["assistant_message_id"], response_metadata)
        if self._post_reply_tasks_enabled and safety_decision is None:
            self.background_scheduler.schedule(
                _run_post_reply_tasks,
                initial_state,
                reply,
                persistence["assistant_message_id"],
                response_metadata,
                memory_enabled=self.memory_enabled,
                memory_llm_client=self.memory_llm_client,
            )
        return response

    def run_post_reply_job(self, payload: Mapping[str, Any]) -> None:
        context = payload.get("context")
        response_metadata = payload.get("response_metadata")
        if not isinstance(context, dict) or not isinstance(response_metadata, dict):
            raise ValueError("Persisted post-reply job has invalid context")
        _run_post_reply_tasks(
            context,
            _required_job_string(payload, "reply"),
            _required_job_string(payload, "assistant_message_id"),
            response_metadata,
            memory_enabled=bool(payload.get("memory_enabled", self.memory_enabled)),
            memory_llm_client=self.memory_llm_client,
        )


def _persist_turn(
    context: dict[str, Any],
    reply: str,
    skill_outputs: Mapping[str, Any],
) -> dict:
    upsert_conversation(
        context["conversation_id"],
        context["user_id"],
        context["character_id"],
    )
    user_message_id = insert_message(
        context["conversation_id"],
        "user",
        context["message"],
    )
    assistant_message_id = insert_message(
        context["conversation_id"],
        "assistant",
        reply,
        metadata={
            "trace": skill_outputs.get("trace", []),
            "rag_chunks": skill_outputs.get("rag_chunks", []),
            "memory_updates": skill_outputs.get("memory_updates", {}),
        },
    )
    return {
        "conversation_id": context["conversation_id"],
        "user_message_id": user_message_id,
        "assistant_message_id": assistant_message_id,
    }


def _run_post_reply_tasks(
    context: dict[str, Any],
    reply: str,
    assistant_message_id: str,
    response_metadata: Mapping[str, Any],
    *,
    memory_enabled: bool,
    memory_llm_client: BaseLLMClient,
) -> None:
    trace = list(response_metadata.get("trace", []))
    memory_updates = dict(response_metadata.get("memory_updates", {}))

    if memory_enabled:
        memory_result = _extract_memory_after_reply(context, reply, memory_llm_client)
        trace.append(memory_result["trace"])
        if memory_result["updates"]:
            memory_updates = memory_result["updates"]

    summary_trace = _summary_trace(
        update_conversation_summary(
            context["conversation_id"],
            llm_client=memory_llm_client,
            keep_recent_turns=RECENT_HISTORY_TURNS,
        )
    )
    if summary_trace is not None:
        trace.append(summary_trace)

    update_message_metadata(
        context["conversation_id"],
        assistant_message_id,
        {
            **dict(response_metadata),
            "trace": trace,
            "memory_updates": memory_updates,
        },
    )


def _extract_memory_after_reply(
    context: dict[str, Any],
    reply: str,
    llm_client: BaseLLMClient,
) -> dict[str, Any]:
    from time import perf_counter

    started_at = perf_counter()
    try:
        updates = write_from_turn(
            context["user_id"],
            context["character_id"],
            context["message"],
            reply,
            llm_client=llm_client,
            include_report=True,
        )
    except Exception as exc:
        trace = _handle_skill_error("memory.extract", exc)
        trace["latency_ms"] = int((perf_counter() - started_at) * 1000)
        return {"updates": {}, "trace": trace}

    extract_report = dict(updates.pop("extract_report", {}))
    trace = {
        "skill": "memory.extract",
        "status": _memory_trace_status(updates, extract_report),
        "latency_ms": int((perf_counter() - started_at) * 1000),
        "summary": {
            **extract_report,
            "saved_count": len(updates.get("saved", [])),
            "skipped_count": len(updates.get("skipped", [])),
        },
    }
    if not updates.get("saved") and not updates.get("skipped"):
        return {"updates": {}, "trace": trace}
    return {"updates": updates, "trace": trace}


def _summary_trace(summary_update: Mapping[str, Any]) -> dict[str, Any] | None:
    status = summary_update.get("status")
    if status == "skipped":
        return None
    if status == "updated":
        return {
            "skill": "context.summary",
            "status": "ok",
            "latency_ms": 0,
            "summary": {
                "summarized_message_count": summary_update.get("summarized_message_count", 0),
                "new_message_count": summary_update.get("new_message_count", 0),
                "path": summary_update.get("path", ""),
            },
        }
    return {
        "skill": "context.summary",
        "status": "error",
        "latency_ms": 0,
        "summary": {},
        "error": str(summary_update.get("error") or "conversation summary failed"),
    }


def _build_response(reply: str, skill_outputs: Mapping[str, Any]) -> dict[str, Any]:
    return ChatResponse(
        reply=reply,
        rag_used=skill_outputs.get("rag_used", False),
        rag_chunks=skill_outputs.get("rag_chunks", []),
        memory_updates=skill_outputs.get("memory_updates", {}),
        trace=skill_outputs.get("trace", []),
    ).model_dump()


def _handle_skill_error(skill_name: str, error: Exception) -> dict[str, Any]:
    return {
        "skill": skill_name,
        "status": "error",
        "latency_ms": 0,
        "summary": {},
        "error": f"{error.__class__.__name__}: {str(error)}",
    }


def _required_chat_string(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"chat {field_name} must be a non-empty string")
    return value.strip()


def _required_graph_reply(final_state: Mapping[str, Any]) -> str:
    reply = final_state.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("Agent graph must return a non-empty reply")
    return reply.strip()


def _required_job_string(payload: Mapping[str, Any], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Persisted post-reply job requires {field_name}")
    return value.strip()
