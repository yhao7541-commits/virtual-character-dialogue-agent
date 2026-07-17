"""Rolling conversation summary persistence and update helpers."""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.conversation_store import load_conversation_messages
from app.core.paths import data_dir
from app.llm.llm_client import BaseLLMClient

SUMMARY_FIELDS = (
    "user_profile",
    "stable_preferences",
    "current_goals",
    "open_questions",
    "important_events",
    "conversation_summary",
)
LIST_FIELDS = (
    "user_profile",
    "stable_preferences",
    "current_goals",
    "open_questions",
    "important_events",
)


def conversation_summary_path(conversation_id: str):
    return data_dir() / "conversations" / f"{_safe_id(conversation_id)}.summary.json"


def load_conversation_summary(conversation_id: str) -> dict[str, Any]:
    path = conversation_summary_path(conversation_id)
    if not path.exists():
        return _empty_summary(conversation_id)

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return _empty_summary(conversation_id)

    if not isinstance(payload, dict) or payload.get("conversation_id") != conversation_id:
        return _empty_summary(conversation_id)
    return {
        "conversation_id": conversation_id,
        "summarized_message_count": _int(payload.get("summarized_message_count")),
        "summary": _normalize_summary(payload.get("summary")),
    }


def update_conversation_summary(
    conversation_id: str,
    *,
    llm_client: BaseLLMClient,
    keep_recent_turns: int,
) -> dict[str, Any]:
    messages = load_conversation_messages(conversation_id)
    recent_message_count = max(0, keep_recent_turns) * 2
    cutoff = max(0, len(messages) - recent_message_count)
    if cutoff <= 0:
        return {"status": "skipped", "reason": "recent window not exceeded"}

    current = load_conversation_summary(conversation_id)
    already_summarized = min(_int(current.get("summarized_message_count")), cutoff)
    new_messages = messages[already_summarized:cutoff]
    if not new_messages:
        return {
            "status": "skipped",
            "reason": "no new messages to summarize",
            "summarized_message_count": already_summarized,
        }

    try:
        summary = _summarize_with_llm(
            llm_client,
            current.get("summary", {}),
            new_messages,
        )
    except Exception as exc:
        return {"status": "error", "error": f"{exc.__class__.__name__}: {exc}"}

    payload = {
        "conversation_id": conversation_id,
        "summarized_message_count": cutoff,
        "summary": summary,
    }
    path = conversation_summary_path(conversation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "status": "updated",
        "summarized_message_count": cutoff,
        "new_message_count": len(new_messages),
        "path": path.name,
    }


def _summarize_with_llm(
    llm_client: BaseLLMClient,
    current_summary: dict[str, Any],
    new_messages: list[dict[str, str]],
) -> dict[str, Any]:
    reply = llm_client.generate(
        [
            SystemMessage(
                content=(
                    "你是对话滚动摘要器。合并已有摘要和新增对话，"
                    "只保留对后续对话有帮助的稳定事实、目标、未解决问题和重要事件。"
                    "只返回 JSON，不要解释。JSON 字段必须是："
                    "user_profile, stable_preferences, current_goals, open_questions, "
                    "important_events, conversation_summary。"
                )
            ),
            HumanMessage(
                content="\n".join(
                    [
                        "已有摘要：",
                        json.dumps(
                            _normalize_summary(current_summary),
                            ensure_ascii=False,
                            indent=2,
                        ),
                        "新增对话：",
                        _format_messages(new_messages),
                    ]
                )
            ),
        ]
    )
    return _normalize_summary(json.loads(_json_payload(reply)))


def _format_messages(messages: list[dict[str, str]]) -> str:
    return "\n".join(f"{item['role']}: {item['content']}" for item in messages)


def _json_payload(reply: str) -> str:
    text = reply.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    return text


def _normalize_summary(value: Any) -> dict[str, Any]:
    source = value if isinstance(value, dict) else {}
    summary = {field: _string_list(source.get(field)) for field in LIST_FIELDS}
    conversation_summary = source.get("conversation_summary")
    summary["conversation_summary"] = (
        conversation_summary.strip() if isinstance(conversation_summary, str) else ""
    )
    return summary


def _empty_summary(conversation_id: str) -> dict[str, Any]:
    return {
        "conversation_id": conversation_id,
        "summarized_message_count": 0,
        "summary": _normalize_summary({}),
    }


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("conversation_id must be a non-empty string")
    if "/" in value or "\\" in value or ":" in value or value in {".", ".."}:
        raise ValueError("conversation_id must be a safe path segment")
    return value.strip()


def _int(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return 0
