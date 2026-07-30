"""Deterministic dependencies for isolated, no-network contract evaluation."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.api.schemas import RetrievedChunk
from app.llm.llm_client import BaseLLMClient
from app.rag.rag_adapter import RAGAdapter


class ImmediateBackgroundScheduler:
    def schedule(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        func(*args, **kwargs)


class OfflineHarnessLLMClient(BaseLLMClient):
    """Small deterministic client that exercises prompt wiring without a provider."""

    def generate(self, messages: list[BaseMessage]) -> str:
        system_text = "\n".join(
            str(message.content) for message in messages if isinstance(message, SystemMessage)
        )
        user_text = next(
            (
                str(message.content)
                for message in reversed(messages)
                if isinstance(message, HumanMessage)
            ),
            "",
        )

        if "长期记忆抽取器" in system_text:
            return "[]"
        if "对话滚动摘要器" in system_text:
            return json.dumps(
                {
                    "user_profile": [],
                    "stable_preferences": [],
                    "current_goals": [],
                    "open_questions": [],
                    "important_events": [],
                    "conversation_summary": "",
                },
                ensure_ascii=False,
            )
        if "还记得" in user_text and "【长期记忆】" in system_text:
            memory_block = system_text.split("【长期记忆】", 1)[1].split(
                "【RAG 上下文】", 1
            )[0]
            return f"我记得：{memory_block.strip()}"
        return "这是离线契约评测回复。"


class OfflineHarnessRAGAdapter(RAGAdapter):
    def _retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> list[RetrievedChunk]:
        del query, top_k, collection
        return [
            RetrievedChunk(
                content="云翎来自北境边城，那里是角色世界观中的重要地点。",
                source="offline_fixture.md",
                score=1.0,
            )
        ]
