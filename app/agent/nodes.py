"""LangGraph nodes for the minimal text chat flow."""

from __future__ import annotations

import json
from time import perf_counter
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.conversation_store import load_recent_messages
from app.agent.conversation_summary import load_conversation_summary
from app.agent.prompt_builder import format_rag_block
from app.agent.router import RAG_INTENT, classify_route, plan_skill_calls
from app.agent.safety_policy import redact_unsafe_claims, validate_assistant_output
from app.agent.state import AgentState
from app.characters.character_manager import CharacterManager
from app.context.context_packer import ContextBudget, pack_chat_context_with_report
from app.llm.llm_client import BaseLLMClient, ToolCall, ToolCallResult, ToolDefinition
from app.llm.llm_client import to_langchain_messages
from app.memory.context_builder import build_memory_context
from app.memory.file_store import memory_root
from app.memory.memory_writer import write_from_turn
from app.memory.memory_retriever import retrieve_topics
from app.rag.rag_adapter import DEFAULT_TOP_K, RAGAdapter

RECENT_HISTORY_TURNS = 8
MEMORY_SEARCH_TOOL_NAME = "memory_search"
MEMORY_SEARCH_TOOL = ToolDefinition(
    name=MEMORY_SEARCH_TOOL_NAME,
    description=(
        "检索用户和当前角色之间的长期记忆。仅当当前回复需要依赖已保存的用户偏好、"
        "身份、边界、历史项目或曾经说过的内容时使用；普通寒暄、当前对话已经包含答案、"
        "或不依赖个人历史的问题不要调用。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "用于检索长期记忆的中文查询，可改写用户问题。",
            },
            "top_k": {
                "type": "integer",
                "description": "最多返回的记忆主题数量。",
                "minimum": 1,
                "maximum": 10,
            },
        },
        "required": ["query"],
    },
)
RAG_SEARCH_TOOL_NAME = "rag_search"
RAG_SEARCH_TOOL = ToolDefinition(
    name=RAG_SEARCH_TOOL_NAME,
    description=(
        "检索外部知识库或项目文档。仅当回答需要资料、文档、知识库内容且当前上下文不足时使用；"
        "普通聊天、只依赖当前对话的问题、或需要个人长期记忆的问题不要调用。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "用于检索知识库的中文查询，可改写用户问题。",
            },
            "top_k": {
                "type": "integer",
                "description": "最多返回的资料片段数量。",
                "minimum": 1,
                "maximum": 10,
            },
        },
        "required": ["query"],
    },
)


def initialize_state_node(state: AgentState) -> AgentState:
    message = _required_state_string(state, "message")
    next_state = dict(state)
    if not next_state.get("messages"):
        next_state["messages"] = [HumanMessage(content=message)]
    next_state.setdefault("rag_used", False)
    next_state.setdefault("rag_chunks", [])
    next_state.setdefault("memory_updates", {})
    next_state.setdefault("trace", [])
    return next_state


def load_context_node(state: AgentState) -> AgentState:
    user_id = _required_state_string(state, "user_id")
    character_id = _required_state_string(state, "character_id")
    conversation_id = _required_state_string(state, "conversation_id")
    message = _required_state_string(state, "message")

    character = _load_character(
        character_id,
        state.get("character_manager"),
        user_id=user_id,
    )
    del message
    memories = {"topics": [], "context": ""}
    conversation_summary = load_conversation_summary(conversation_id)["summary"]
    conversation_history = load_recent_messages(conversation_id, max_turns=RECENT_HISTORY_TURNS)
    return {
        **state,
        "character": character,
        "memories": memories,
        "conversation_summary": conversation_summary,
        "conversation_history": conversation_history,
    }


def _load_character(
    character_id: str,
    character_manager: Any | None = None,
    *,
    user_id: str = "",
) -> dict[str, Any]:
    manager = character_manager or CharacterManager()
    if user_id and hasattr(manager, "get_character_for_user"):
        return manager.get_character_for_user(user_id, character_id)
    return manager.get_character(character_id)


def _load_memories(
    user_id: str,
    character_id: str,
    conversation_id: str,
    message: str,
) -> dict[str, Any]:
    topics = retrieve_topics(user_id, character_id, conversation_id, message)
    return {
        "topics": topics,
        "context": build_memory_context(always_load=[], topics=topics),
    }


def load_memory_context_node(state: AgentState) -> AgentState:
    trace = list(state.get("trace", []))
    query = _required_state_string(state, "message")
    if not bool(state.get("memory_enabled", True)):
        trace.append(
            {
                "skill": "memory.search",
                "status": "skipped",
                "latency_ms": 0,
                "summary": {"reason": "memory disabled"},
            }
        )
        return {
            **state,
            "memories": {"topics": [], "context": ""},
            "memory_preloaded": True,
            "memory_query": query,
            "trace": trace,
        }

    started_at = perf_counter()
    try:
        user_id = _required_state_string(state, "user_id")
        character_id = _required_state_string(state, "character_id")
        if memory_root(user_id, character_id).exists():
            memories = _load_memories(
                user_id,
                character_id,
                _required_state_string(state, "conversation_id"),
                query,
            )
        else:
            memories = {"topics": [], "context": ""}
        trace.append(
            {
                "skill": "memory.search",
                "status": "ok",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {
                    "topic_count": len(memories.get("topics", [])),
                    "retrieval_method": "hybrid",
                },
            }
        )
    except Exception as exc:
        memories = {"topics": [], "context": ""}
        trace.append(
            {
                "skill": "memory.search",
                "status": "error",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {"retrieval_method": "hybrid"},
                "error": str(exc),
            }
        )
    return {
        **state,
        "memories": memories,
        "memory_preloaded": True,
        "memory_query": query,
        "trace": trace,
    }


def route_node(state: AgentState) -> AgentState:
    message = _required_state_string(state, "message")
    skill_plan = plan_skill_calls(
        message,
        {
            "character": state.get("character"),
            "memories": state.get("memories"),
        },
    )
    return {
        **state,
        "skill_plan": skill_plan,
        "route": {
            "rag": "rag.search" in skill_plan,
            "memory_search": "memory.search" in skill_plan,
            "safety": "safety.check" in skill_plan,
            "tts": "tts.synthesize" in skill_plan,
        },
    }


def run_tools_node(state: AgentState) -> AgentState:
    skill_outputs: dict[str, Any] = {}
    if state.get("character"):
        skill_outputs["character.get_profile"] = state["character"]
    if state.get("memories"):
        skill_outputs["memory.search"] = state["memories"]
    if state.get("rag_chunks"):
        skill_outputs["rag.search"] = {"chunks": list(state.get("rag_chunks", []))}
    return {**state, "skill_outputs": skill_outputs}


def build_prompt_node(state: AgentState) -> AgentState:
    character = state.get("character")
    if not isinstance(character, dict):
        raise ValueError("AgentState requires character before building prompt")

    memories = state.get("memories", {})
    memory_topics = memories.get("topics", []) if isinstance(memories, dict) else []
    context_budget = state.get("context_budget")
    packed_context = pack_chat_context_with_report(
        character=character,
        memories=[_memory_prompt_item(topic) for topic in memory_topics],
        rag_chunks=list(state.get("rag_chunks", [])),
        user_message=_required_state_string(state, "message"),
        conversation_history=list(state.get("conversation_history", [])),
        conversation_summary=dict(state.get("conversation_summary", {})),
        budget=context_budget if isinstance(context_budget, ContextBudget) else None,
    )
    return {
        **state,
        "messages": to_langchain_messages(packed_context.messages),
        "context_report": packed_context.report,
    }


def call_llm_node(state: AgentState) -> AgentState:
    llm_client = state.get("llm_client")
    if llm_client is None:
        raise ValueError("AgentState requires llm_client before calling the LLM node")

    return _call_llm(
        state,
        llm_client,
        rag_adapter=state.get("rag_adapter"),
        rag_collection=str(state.get("rag_collection") or "knowledge_hub"),
    )


def create_call_llm_node(
    llm_client: BaseLLMClient,
    rag_adapter: RAGAdapter | None = None,
    rag_collection: str = "knowledge_hub",
):
    def bound_call_llm_node(state: AgentState) -> AgentState:
        return _call_llm(
            state,
            llm_client,
            rag_adapter=rag_adapter,
            rag_collection=rag_collection,
        )

    return bound_call_llm_node


def create_route_rag_node(llm_client: BaseLLMClient | None = None):
    def route_rag_node(state: AgentState) -> AgentState:
        message = _required_state_string(state, "message")
        messages = _get_messages(state)
        router_llm_client = llm_client or state.get("llm_client")
        if len(messages) <= 1:
            router_llm_client = None
        decision = classify_route(
            message,
            messages=messages,
            llm_client=router_llm_client,
        )
        trace = list(state.get("trace", []))
        if decision.intent == RAG_INTENT:
            trace.append(
                {
                    "skill": "rag.route",
                    "status": "ok",
                    "latency_ms": 0,
                    "summary": {
                        "intent": decision.intent,
                        "source": decision.source,
                        "confidence": decision.confidence,
                        "reason": decision.reason,
                    },
                }
            )
        return {
            **state,
            "rag_decision": {
                "intent": decision.intent,
                "source": decision.source,
                "confidence": decision.confidence,
                "reason": decision.reason,
            },
            "rag_query": decision.rewritten_query or message,
            "rag_routed": True,
            "trace": trace,
        }

    return route_rag_node


def route_after_rag_decision(state: AgentState) -> str:
    decision = state.get("rag_decision", {})
    if isinstance(decision, dict) and decision.get("intent") == RAG_INTENT:
        return "rag_search"
    return "call_llm"


def create_rag_search_node(
    rag_adapter: RAGAdapter | None,
    collection: str,
):
    def rag_search_node(state: AgentState) -> AgentState:
        trace = list(state.get("trace", []))
        started_at = perf_counter()
        query = _optional_state_string(state, "rag_query") or _required_state_string(
            state, "message"
        )

        if rag_adapter is None:
            trace.append(
                {
                    "skill": "rag.search",
                    "status": "skipped",
                    "latency_ms": int((perf_counter() - started_at) * 1000),
                    "summary": {"reason": "rag adapter not configured"},
                }
            )
            return {
                **state,
                "rag_used": False,
                "rag_chunks": [],
                "rag_search_query": query,
                "trace": trace,
            }

        try:
            chunks = rag_adapter.retrieve(query, top_k=DEFAULT_TOP_K, collection=collection)
        except Exception as exc:
            trace.append(
                {
                    "skill": "rag.search",
                    "status": "error",
                    "latency_ms": int((perf_counter() - started_at) * 1000),
                    "summary": {"query": query, "collection": collection},
                    "error": str(exc),
                }
            )
            return {
                **state,
                "rag_used": False,
                "rag_chunks": [],
                "rag_search_query": query,
                "trace": trace,
            }

        public_chunks = [_public_chunk(chunk) for chunk in chunks]
        trace.append(
            {
                "skill": "rag.search",
                "status": "ok",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {
                    "query": query,
                    "collection": collection,
                    "chunk_count": len(public_chunks),
                },
            }
        )
        return {
            **state,
            "rag_used": bool(public_chunks),
            "rag_chunks": public_chunks,
            "rag_search_query": query,
            "trace": trace,
        }

    return rag_search_node


def append_rag_context_node(state: AgentState) -> AgentState:
    rag_chunks = list(state.get("rag_chunks", []))
    if not rag_chunks:
        return state

    return {
        **state,
        "messages": [
            SystemMessage(content=format_rag_block(rag_chunks)),
            *_get_messages(state),
        ],
    }


def _call_llm(
    state: AgentState,
    llm_client: BaseLLMClient,
    *,
    rag_adapter: RAGAdapter | None = None,
    rag_collection: str = "knowledge_hub",
) -> AgentState:
    messages = _get_messages(state)
    started_at = perf_counter()
    trace = list(state.get("trace", []))

    try:
        tools = _available_tools(state, rag_adapter)
        if tools:
            tool_result = llm_client.generate_with_tools(messages, tools)
            latency_ms = int((perf_counter() - started_at) * 1000)
            if tool_result.tool_calls:
                trace.append(
                    _llm_trace_item(
                        latency_ms=latency_ms,
                        message_count=len(messages),
                        tool_call_count=len(tool_result.tool_calls),
                        context_report=state.get("context_report"),
                    )
                )
                return _call_llm_after_tools(
                    state,
                    llm_client,
                    messages,
                    tool_result,
                    trace,
                    rag_adapter=rag_adapter,
                    rag_collection=rag_collection,
                )
            reply = tool_result.content
        else:
            reply = llm_client.generate(messages)
    except Exception as exc:
        latency_ms = int((perf_counter() - started_at) * 1000)
        trace.append(
            {
                "skill": "llm.generate",
                "status": "error",
                "latency_ms": latency_ms,
                "summary": {"message_count": len(messages)},
                "error": str(exc),
            }
        )
        state["trace"] = trace
        raise

    latency_ms = int((perf_counter() - started_at) * 1000)
    trace.append(
        _llm_trace_item(
            latency_ms=latency_ms,
            message_count=len(messages),
            context_report=state.get("context_report"),
        )
    )

    return {**state, "messages": [*messages, AIMessage(content=reply)], "reply": reply, "trace": trace}


def _call_llm_after_tools(
    state: AgentState,
    llm_client: BaseLLMClient,
    messages: list[BaseMessage],
    tool_result: ToolCallResult,
    trace: list[dict[str, Any]],
    *,
    rag_adapter: RAGAdapter | None,
    rag_collection: str,
) -> AgentState:
    tool_messages, tool_state, trace = _run_tool_calls(
        state,
        tool_result.tool_calls,
        trace,
        rag_adapter=rag_adapter,
        rag_collection=rag_collection,
    )
    messages_with_tools = [
        *messages,
        _assistant_tool_call_message(tool_result),
        *tool_messages,
    ]
    started_at = perf_counter()
    reply = llm_client.generate(messages_with_tools)
    trace.append(
        _llm_trace_item(
            latency_ms=int((perf_counter() - started_at) * 1000),
            message_count=len(messages_with_tools),
            context_report=state.get("context_report"),
        )
    )
    return {
        **state,
        "messages": [*messages_with_tools, AIMessage(content=reply)],
        **tool_state,
        "reply": reply,
        "trace": trace,
    }


def _run_tool_calls(
    state: AgentState,
    tool_calls: list[ToolCall],
    trace: list[dict[str, Any]],
    *,
    rag_adapter: RAGAdapter | None,
    rag_collection: str,
) -> tuple[list[ToolMessage], dict[str, Any], list[dict[str, Any]]]:
    memories = dict(state.get("memories", {"topics": [], "context": ""}))
    rag_chunks = list(state.get("rag_chunks", []))
    rag_used = bool(state.get("rag_used", False))
    tool_messages: list[ToolMessage] = []

    for tool_call in tool_calls:
        if tool_call.name == MEMORY_SEARCH_TOOL_NAME:
            tool_message, memories, trace = _run_memory_tool_call(state, tool_call, trace)
            tool_messages.append(tool_message)
            continue
        if tool_call.name == RAG_SEARCH_TOOL_NAME:
            tool_message, rag_chunks, rag_used, trace = _run_rag_tool_call(
                tool_call,
                rag_adapter=rag_adapter,
                rag_collection=rag_collection,
                state=state,
                trace=trace,
            )
            tool_messages.append(tool_message)
            continue
        tool_messages.append(
            ToolMessage(
                content=json.dumps({"error": f"Unsupported tool: {tool_call.name}"}),
                tool_call_id=tool_call.id,
            )
        )

    return (
        tool_messages,
        {"memories": memories, "rag_chunks": rag_chunks, "rag_used": rag_used},
        trace,
    )


def _run_memory_tool_call(
    state: AgentState,
    tool_call: ToolCall,
    trace: list[dict[str, Any]],
) -> tuple[ToolMessage, dict[str, Any], list[dict[str, Any]]]:
    user_id = _required_state_string(state, "user_id")
    character_id = _required_state_string(state, "character_id")
    conversation_id = _required_state_string(state, "conversation_id")
    memories = {"topics": [], "context": ""}

    query = _tool_query(tool_call) or _required_state_string(state, "message")
    if state.get("memory_preloaded") and state.get("memory_query") == query:
        memories = dict(state.get("memories", memories))
        return (
            ToolMessage(
                content=json.dumps(_public_memory_tool_result(memories), ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            memories,
            trace,
        )

    started_at = perf_counter()
    top_k = _tool_top_k(tool_call)
    try:
        topics = retrieve_topics(
            user_id,
            character_id,
            conversation_id,
            query,
            top_k=top_k,
            embedding_client=state.get("memory_embedding_client"),
        )
        memories = {
            "topics": topics,
            "context": build_memory_context(always_load=[], topics=topics),
        }
        trace.append(
            {
                "skill": "memory.search",
                "status": "ok",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {
                    "query": query,
                    "topic_count": len(topics),
                    "retrieval_method": "hybrid",
                },
            }
        )
        return (
            ToolMessage(
                content=json.dumps(_public_memory_tool_result(memories), ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            memories,
            trace,
        )
    except Exception as exc:
        trace.append(
            {
                "skill": "memory.search",
                "status": "error",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {"query": query, "retrieval_method": "hybrid"},
                "error": str(exc),
            }
        )
        return (
            ToolMessage(
                content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            memories,
            trace,
        )


def _run_rag_tool_call(
    tool_call: ToolCall,
    *,
    rag_adapter: RAGAdapter | None,
    rag_collection: str,
    state: AgentState,
    trace: list[dict[str, Any]],
) -> tuple[ToolMessage, list[dict[str, Any]], bool, list[dict[str, Any]]]:
    started_at = perf_counter()
    query = _tool_query(tool_call) or _required_state_string(state, "message")
    top_k = _tool_top_k(tool_call, default=DEFAULT_TOP_K)

    if state.get("rag_routed") and state.get("rag_search_query") == query:
        existing_chunks = list(state.get("rag_chunks", []))
        return (
            ToolMessage(
                content=json.dumps(
                    _public_rag_tool_result(existing_chunks),
                    ensure_ascii=False,
                ),
                tool_call_id=tool_call.id,
            ),
            existing_chunks,
            bool(existing_chunks),
            trace,
        )

    if rag_adapter is None:
        trace.append(
            {
                "skill": "rag.search",
                "status": "skipped",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {"reason": "rag adapter not configured"},
            }
        )
        return (
            ToolMessage(
                content=json.dumps({"error": "RAG adapter not configured"}, ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            [],
            False,
            trace,
        )

    try:
        chunks = rag_adapter.retrieve(query, top_k=top_k, collection=rag_collection)
        public_chunks = [_public_chunk(chunk) for chunk in chunks]
        trace.append(
            {
                "skill": "rag.search",
                "status": "ok",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {
                    "query": query,
                    "collection": rag_collection,
                    "chunk_count": len(public_chunks),
                },
            }
        )
        return (
            ToolMessage(
                content=json.dumps(_public_rag_tool_result(public_chunks), ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            public_chunks,
            bool(public_chunks),
            trace,
        )
    except Exception as exc:
        trace.append(
            {
                "skill": "rag.search",
                "status": "error",
                "latency_ms": int((perf_counter() - started_at) * 1000),
                "summary": {"query": query, "collection": rag_collection},
                "error": str(exc),
            }
        )
        return (
            ToolMessage(
                content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                tool_call_id=tool_call.id,
            ),
            [],
            False,
            trace,
        )


def _assistant_tool_call_message(tool_result: ToolCallResult) -> AIMessage:
    if tool_result.assistant_message is not None:
        return tool_result.assistant_message
    return AIMessage(
        content=tool_result.content,
        additional_kwargs={
            "tool_calls": [
                {
                    "id": tool_call.id,
                    "type": "function",
                    "function": {
                        "name": tool_call.name,
                        "arguments": json.dumps(tool_call.arguments, ensure_ascii=False),
                    },
                }
                for tool_call in tool_result.tool_calls
            ]
        },
    )


def _tool_query(tool_call: ToolCall) -> str:
    query = tool_call.arguments.get("query")
    return query.strip() if isinstance(query, str) else ""


def _tool_top_k(tool_call: ToolCall, default: int = 3) -> int:
    top_k = tool_call.arguments.get("top_k", default)
    if not isinstance(top_k, int) or isinstance(top_k, bool):
        return default
    return min(max(top_k, 1), 10)


def _available_tools(state: AgentState, rag_adapter: RAGAdapter | None) -> list[ToolDefinition]:
    tools = []
    if _memory_tool_enabled(state):
        tools.append(MEMORY_SEARCH_TOOL)
    if rag_adapter is not None:
        tools.append(RAG_SEARCH_TOOL)
    return tools


def _public_memory_tool_result(memories: dict[str, Any]) -> dict[str, Any]:
    topics = memories.get("topics", [])
    return {
        "topics": [
            {
                "path": topic.get("path"),
                "name": topic.get("name"),
                "content": topic.get("content"),
                "score": topic.get("score"),
                "vector_score": topic.get("vector_score"),
                "bm25_score": topic.get("bm25_score"),
                "retrieval_method": topic.get("retrieval_method"),
            }
            for topic in topics
            if isinstance(topic, dict)
        ],
        "context": memories.get("context", ""),
    }


def _public_rag_tool_result(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    return {"chunks": chunks}


def _memory_tool_enabled(state: AgentState) -> bool:
    return (
        bool(state.get("memory_enabled", True))
        and isinstance(state.get("user_id"), str)
        and isinstance(state.get("character_id"), str)
        and isinstance(state.get("conversation_id"), str)
    )


def _llm_trace_item(
    *,
    latency_ms: int,
    message_count: int,
    context_report: Any | None = None,
    tool_call_count: int | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {"message_count": message_count}
    if isinstance(context_report, dict):
        summary["context"] = context_report
    if tool_call_count is not None and tool_call_count > 0:
        summary["tool_call_count"] = tool_call_count
    return {
        "skill": "llm.generate",
        "status": "ok",
        "latency_ms": latency_ms,
        "summary": summary,
    }


def safety_node(state: AgentState) -> AgentState:
    reply = _required_state_string(state, "reply")
    character = state.get("character", {})
    trace = list(state.get("trace", []))
    violations = validate_assistant_output(reply, character if isinstance(character, dict) else {})
    safe_reply = redact_unsafe_claims(reply) if violations else reply
    trace.append(
        {
            "skill": "safety.check",
            "status": "ok",
            "latency_ms": 0,
            "summary": {"violations": violations},
        }
    )
    return {**state, "reply": safe_reply, "trace": trace}


def memory_write_node(state: AgentState) -> AgentState:
    return _memory_write(state, state.get("memory_llm_client"))


def create_memory_write_node(llm_client: BaseLLMClient | None):
    def bound_memory_write_node(state: AgentState) -> AgentState:
        return _memory_write(state, llm_client)

    return bound_memory_write_node


def _memory_write(
    state: AgentState,
    llm_client: BaseLLMClient | None,
) -> AgentState:
    if not bool(state.get("memory_enabled", True)):
        return {**state, "memory_updates": dict(state.get("memory_updates", {}))}

    user_id = _required_state_string(state, "user_id")
    character_id = _required_state_string(state, "character_id")
    message = _required_state_string(state, "message")
    reply = _required_state_string(state, "reply")

    started_at = perf_counter()
    updates = write_from_turn(
        user_id,
        character_id,
        message,
        reply,
        llm_client=llm_client,
        include_report=True,
    )
    extract_report = dict(updates.pop("extract_report", {}))
    trace = list(state.get("trace", []))
    trace.append(
        {
            "skill": "memory.extract",
            "status": _memory_trace_status(updates, extract_report),
            "latency_ms": int((perf_counter() - started_at) * 1000),
            "summary": {
                **extract_report,
                "saved_count": len(updates.get("saved", [])),
                "skipped_count": len(updates.get("skipped", [])),
            },
        }
    )

    if not updates.get("saved") and not updates.get("skipped"):
        return {**state, "trace": trace}
    return {**state, "memory_updates": updates, "trace": trace}


def _memory_trace_status(updates: dict[str, Any], extract_report: dict[str, Any]) -> str:
    if (
        not updates.get("saved")
        and not updates.get("skipped")
        and int(extract_report.get("candidate_count", 0)) == 0
    ):
        return "skipped"
    return "ok"


def finalize_node(state: AgentState) -> AgentState:
    reply = _required_state_string(state, "reply")
    return {
        "reply": reply,
        "rag_used": bool(state.get("rag_used", False)),
        "rag_chunks": list(state.get("rag_chunks", [])),
        "memory_updates": dict(state.get("memory_updates", {})),
        "trace": list(state.get("trace", [])),
    }


def _get_messages(state: AgentState) -> list[BaseMessage]:
    messages = state.get("messages")
    if messages:
        return list(messages)

    message = _required_state_string(state, "message")
    return [HumanMessage(content=message)]


def _required_state_string(state: AgentState, field_name: str) -> str:
    value = state.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"AgentState requires non-empty {field_name}")
    return value.strip()


def _optional_state_string(state: AgentState, field_name: str) -> str:
    value = state.get(field_name)
    if isinstance(value, str):
        return value.strip()
    return ""


def _public_chunk(chunk: Any) -> dict[str, Any]:
    if hasattr(chunk, "model_dump"):
        return chunk.model_dump()
    if isinstance(chunk, dict):
        return dict(chunk)
    raise ValueError("RAG adapter must return RetrievedChunk or dict items")


def _memory_prompt_item(topic: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": topic.get("content", ""),
        "memory_type": topic.get("type") or topic.get("memory_type") or "topic",
        "importance": topic.get("priority") or topic.get("importance"),
    }
