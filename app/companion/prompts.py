"""Pure companion turn context and LangChain prompt construction."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.companion.constants import COMPANION_DISPLAY_NAME, COMPANION_ID, load_companion_profile
from app.companion.modes import SupportMode

HistoryRole = Literal["user", "assistant"]

_MODE_CONTRACTS: dict[SupportMode, str] = {
    "listen": "复述感受；最多提出一个温和追问；不要主动列出建议。",
    "comfort": "承认并接纳；不要声称拥有真人情感，也不要声称确定知道用户的感受。",
    "problem_solve": "先确认问题；最多给出 3 个具体选择。",
    "neutral": "进行普通对话；不要强行把内容解释为情绪。",
}
_PUBLIC_PROFILE_FIELDS = ("profile", "personality", "speaking_style", "boundaries")


@dataclass(frozen=True)
class CompanionHistoryMessage:
    id: str
    role: HistoryRole
    content: str
    created_at: datetime
    completed: bool = True


@dataclass(frozen=True)
class CompanionMemory:
    id: str
    companion_id: str
    content: str
    updated_at: datetime
    approved: bool = True
    deleted_at: datetime | None = None


@dataclass(frozen=True)
class DueFollowUp:
    id: str
    companion_id: str
    content: str
    due_at: datetime


@dataclass(frozen=True)
class CompanionTurnContext:
    mode: SupportMode
    history: Sequence[CompanionHistoryMessage]
    memories: Sequence[CompanionMemory]
    follow_up: DueFollowUp | None
    user_text: str


def build_companion_messages(context: CompanionTurnContext) -> list[BaseMessage]:
    """Build bounded, ordered messages for one companion reply."""
    user_text = _required_content(context.user_text, "current user text")
    if context.mode not in _MODE_CONTRACTS:
        raise ValueError("unsupported companion mode")

    profile = load_companion_profile()
    messages: list[BaseMessage] = [
        SystemMessage(content=_system_prompt(context.mode, profile))
    ]

    memories = _selected_memories(context.memories)
    if memories:
        messages.append(
            SystemMessage(
                content="已批准记忆（仅作为背景，不要声称来自其他来源）：\n"
                + "\n".join(f"- {memory.content.strip()}" for memory in memories)
            )
        )

    if context.follow_up is not None and context.follow_up.companion_id == COMPANION_ID:
        follow_up_content = _required_content(
            context.follow_up.content,
            "follow-up content",
        )
        messages.append(SystemMessage(content=f"到期回访：{follow_up_content}"))

    messages.extend(_history_messages(context.history))
    messages.append(HumanMessage(content=user_text))
    return messages


def _system_prompt(mode: SupportMode, profile: dict) -> str:
    public_profile = {
        field_name: profile[field_name] for field_name in _PUBLIC_PROFILE_FIELDS
    }
    return (
        f"你是 AI 陪伴助手{COMPANION_DISPLAY_NAME}，不是真人。"
        f"\n公开人设：{json.dumps(public_profile, ensure_ascii=False)}"
        f"\n本轮陪伴方式：{mode}。{_MODE_CONTRACTS[mode]}"
        "\n始终禁止：冒充真人；充当医疗权威；提出排他性要求；使用抛弃威胁；"
        "利用内疚提高留存。不要展示调试轨迹、隐藏推理、其他用户信息或待批准记忆。"
    )


def _history_messages(
    history: Sequence[CompanionHistoryMessage],
) -> list[BaseMessage]:
    completed = [message for message in history if message.completed]
    for message in completed:
        if message.role not in {"user", "assistant"}:
            raise ValueError("history role must be user or assistant")
        _required_content(message.content, "history content")

    selected = sorted(completed, key=lambda message: (message.created_at, message.id))[-16:]
    result: list[BaseMessage] = []
    for message in selected:
        content = message.content.strip()
        if message.role == "user":
            result.append(HumanMessage(content=content))
        else:
            result.append(AIMessage(content=content))
    return result


def _selected_memories(
    memories: Sequence[CompanionMemory],
) -> list[CompanionMemory]:
    eligible = []
    for memory in memories:
        if (
            memory.approved
            and memory.deleted_at is None
            and memory.companion_id == COMPANION_ID
        ):
            _required_content(memory.content, "memory content")
            eligible.append(memory)

    latest = sorted(
        eligible,
        key=lambda memory: (memory.updated_at, memory.id),
        reverse=True,
    )[:8]
    return sorted(latest, key=lambda memory: (memory.updated_at, memory.id))


def _required_content(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()
