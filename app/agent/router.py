"""Routing for optional RAG lookup."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.memory.memory_extractor import extract_memories

RAG_INTENT = "rag"
CHAT_INTENT = "chat"
EXPLICIT_CHAT_SOURCE = "explicit_chat"
EXPLICIT_RAG_SOURCE = "explicit_rag"
LLM_SOURCE = "llm"
FALLBACK_SOURCE = "fallback"
LLM_ROUTER_CONFIDENCE_THRESHOLD = 0.7

RAG_KEYWORDS = (
    "查一下",
    "根据设定",
    "知识库",
    "文档里",
    "设定",
    "背景",
    "世界观",
    "剧情",
    "你来自哪里",
    "介绍一下",
    "资料",
    "是什么地方",
)

NO_RAG_KEYWORDS = (
    "不用查",
    "别查",
    "不要查",
    "不查资料",
    "不用检索",
    "别检索",
    "不要检索",
    "不用知识库",
    "不要用知识库",
    "陪我聊",
)

CHAT_ONLY_MESSAGES = ("继续", "哈哈", "嗯", "好", "今天好累")


@dataclass(frozen=True)
class RouteDecision:
    intent: str
    source: str
    confidence: float
    reason: str
    rewritten_query: str | None = None


def classify_intent(message: str) -> str:
    return classify_route(message).intent


def should_use_rag(message: str) -> bool:
    return classify_intent(message) == RAG_INTENT


def plan_skill_calls(message: str, context: dict[str, Any]) -> list[str]:
    del context
    plan = ["character.get_profile"]
    if should_search_memory(message):
        plan.append("memory.search")
    if should_use_rag(message):
        plan.append("rag.search")
    if _should_synthesize_tts(message):
        plan.append("tts.synthesize")
    if should_check_safety(message):
        plan.append("safety.check")
    return plan


def should_search_memory(message: str) -> bool:
    return isinstance(message, str) and bool(message.strip())


def should_write_memory(message: str, reply: str) -> bool:
    return bool(extract_memories(message, reply))


def should_check_safety(message: str, reply: str | None = None) -> bool:
    return bool((message or "").strip() or (reply or "").strip())


def classify_route(
    message: str,
    *,
    messages: Sequence[BaseMessage] | None = None,
    llm_client: Any | None = None,
) -> RouteDecision:
    if not isinstance(message, str) or not message.strip():
        return RouteDecision(
            intent=CHAT_INTENT,
            source=FALLBACK_SOURCE,
            confidence=1.0,
            reason="blank message",
        )

    normalized_message = message.strip()
    if _has_explicit_chat_intent(normalized_message):
        return RouteDecision(
            intent=CHAT_INTENT,
            source=EXPLICIT_CHAT_SOURCE,
            confidence=1.0,
            reason="explicit chat-only instruction",
        )

    if _has_explicit_rag_intent(normalized_message):
        return RouteDecision(
            intent=RAG_INTENT,
            source=EXPLICIT_RAG_SOURCE,
            confidence=1.0,
            reason="explicit RAG intent",
            rewritten_query=normalized_message,
        )

    if llm_client is None:
        return RouteDecision(
            intent=CHAT_INTENT,
            source=FALLBACK_SOURCE,
            confidence=0.0,
            reason="ambiguous message without LLM router",
        )

    return _classify_with_llm_router(normalized_message, messages=messages, llm_client=llm_client)


def _has_explicit_chat_intent(message: str) -> bool:
    compact = _compact_message(message)
    if compact in CHAT_ONLY_MESSAGES:
        return True
    return any(keyword in message for keyword in NO_RAG_KEYWORDS)


def _has_explicit_rag_intent(message: str) -> bool:
    return any(keyword in message for keyword in RAG_KEYWORDS)


def _classify_with_llm_router(
    message: str,
    *,
    messages: Sequence[BaseMessage] | None,
    llm_client: Any,
) -> RouteDecision:
    try:
        reply = llm_client.generate(_build_llm_router_messages(message, messages))
        decision = _parse_llm_router_reply(reply)
    except Exception as exc:
        return RouteDecision(
            intent=CHAT_INTENT,
            source=FALLBACK_SOURCE,
            confidence=0.0,
            reason=f"LLM router failed: {exc.__class__.__name__}",
        )

    if decision.confidence < LLM_ROUTER_CONFIDENCE_THRESHOLD:
        return RouteDecision(
            intent=CHAT_INTENT,
            source=FALLBACK_SOURCE,
            confidence=decision.confidence,
            reason="LLM router confidence below threshold",
        )

    return decision


def _build_llm_router_messages(
    message: str,
    messages: Sequence[BaseMessage] | None,
) -> list[BaseMessage]:
    recent_context = _format_recent_messages(messages)
    user_content = "\n".join(
        [
            f"当前用户消息：{message}",
            "最近上下文：",
            recent_context or "无",
            "只返回 JSON，不要回答用户问题。",
        ]
    )
    return [
        SystemMessage(
            content=(
                "你是 RAG 路由分类器，只判断当前回复是否需要检索外部设定资料。"
                '返回 JSON：{"intent":"rag|chat","confidence":0.0,"reason":"...",'
                '"rewritten_query":"..."}。'
            )
        ),
        HumanMessage(content=user_content),
    ]


def _format_recent_messages(messages: Sequence[BaseMessage] | None) -> str:
    if not messages:
        return ""

    lines: list[str] = []
    for message in list(messages)[-6:]:
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            continue
        role = getattr(message, "type", message.__class__.__name__)
        lines.append(f"{role}: {content.strip()}")
    return "\n".join(lines)


def _parse_llm_router_reply(reply: str) -> RouteDecision:
    if not isinstance(reply, str):
        raise ValueError("LLM router reply must be a string")

    payload = json.loads(reply)
    if not isinstance(payload, dict):
        raise ValueError("LLM router reply must be a JSON object")

    intent = payload.get("intent")
    if intent not in {RAG_INTENT, CHAT_INTENT}:
        raise ValueError("LLM router intent must be rag or chat")

    confidence = payload.get("confidence")
    if not isinstance(confidence, int | float):
        raise ValueError("LLM router confidence must be a number")

    reason = payload.get("reason")
    rewritten_query = payload.get("rewritten_query")
    return RouteDecision(
        intent=intent,
        source=LLM_SOURCE,
        confidence=float(confidence),
        reason=reason.strip() if isinstance(reason, str) and reason.strip() else "LLM router",
        rewritten_query=rewritten_query.strip()
        if isinstance(rewritten_query, str) and rewritten_query.strip()
        else None,
    )


def _compact_message(message: str) -> str:
    return message.strip().strip("。！？!?，, ")


def _should_synthesize_tts(message: str) -> bool:
    return any(keyword in message for keyword in ("朗读", "语音回复", "读出来"))
