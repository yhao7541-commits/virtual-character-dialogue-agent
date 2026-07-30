"""LangGraph state for the minimal chat orchestrator."""

from __future__ import annotations

from typing import Any, TypedDict

from langchain_core.messages import BaseMessage

from app.context.context_packer import ContextBudget
from app.llm.embedding_client import BaseEmbeddingClient
from app.llm.llm_client import BaseLLMClient
from app.rag.rag_adapter import RAGAdapter


class AgentState(TypedDict, total=False):
    user_id: str
    character_id: str
    conversation_id: str
    message: str
    messages: list[BaseMessage]
    llm_client: BaseLLMClient
    memory_llm_client: BaseLLMClient
    memory_embedding_client: BaseEmbeddingClient
    memory_enabled: bool
    character_manager: Any
    character: dict[str, Any]
    memories: dict[str, Any]
    memory_preloaded: bool
    memory_query: str
    conversation_summary: dict[str, Any]
    conversation_history: list[dict[str, Any]]
    context_budget: ContextBudget
    context_report: dict[str, Any]
    skill_plan: list[str]
    route: dict[str, Any]
    reply: str
    rag_decision: dict[str, Any]
    rag_query: str
    rag_search_query: str
    rag_routed: bool
    rag_adapter: RAGAdapter
    rag_collection: str
    rag_used: bool
    rag_chunks: list[dict[str, Any]]
    memory_updates: dict[str, Any]
    trace: list[dict[str, Any]]


class AgentOutputState(TypedDict):
    reply: str
    rag_used: bool
    rag_chunks: list[dict[str, Any]]
    memory_updates: dict[str, Any]
    trace: list[dict[str, Any]]
