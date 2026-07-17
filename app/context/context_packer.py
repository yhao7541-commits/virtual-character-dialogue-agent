"""Budget-aware prompt context packing."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Any, Callable

from app.agent.prompt_builder import (
    build_system_prompt,
    format_memory_block,
    format_rag_block,
)


@dataclass(frozen=True)
class ContextBudget:
    summary_tokens: int = 800
    history_tokens: int = 1200
    memory_tokens: int = 900
    rag_tokens: int = 1200


@dataclass(frozen=True)
class PackedContext:
    messages: list[dict[str, str]]
    report: dict[str, Any]


def pack_chat_context(
    *,
    character: dict[str, Any],
    memories: list[dict[str, Any]],
    rag_chunks: list[dict[str, Any]],
    conversation_history: list[dict[str, Any]],
    user_message: str,
    conversation_summary: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
) -> list[dict[str, str]]:
    return pack_chat_context_with_report(
        character=character,
        memories=memories,
        rag_chunks=rag_chunks,
        conversation_history=conversation_history,
        conversation_summary=conversation_summary,
        user_message=user_message,
        budget=budget,
    ).messages


def pack_chat_context_with_report(
    *,
    character: dict[str, Any],
    memories: list[dict[str, Any]],
    rag_chunks: list[dict[str, Any]],
    conversation_history: list[dict[str, Any]],
    user_message: str,
    conversation_summary: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
) -> PackedContext:
    selected_budget = budget or ContextBudget()
    selected_memories = _fit_items(
        _rank_memories(memories),
        selected_budget.memory_tokens,
        format_memory_block,
    )
    selected_rag_chunks = _fit_items(
        _rank_rag_chunks(rag_chunks),
        selected_budget.rag_tokens,
        format_rag_block,
    )
    summary_block = _fit_summary(conversation_summary or {}, selected_budget.summary_tokens)
    selected_history = _fit_history(conversation_history, selected_budget.history_tokens)
    sections = [build_system_prompt(character)]
    if summary_block:
        sections.append(summary_block)
    sections.extend([format_memory_block(selected_memories), format_rag_block(selected_rag_chunks)])
    system_content = "\n\n".join(sections)

    messages = [
        {"role": "system", "content": system_content},
        *selected_history,
        {"role": "user", "content": _required_string(user_message, "user_message")},
    ]
    return PackedContext(
        messages=messages,
        report=_build_report(
            budget=selected_budget,
            system_content=system_content,
            summary_block=summary_block,
            selected_history=selected_history,
            selected_memories=selected_memories,
            selected_rag_chunks=selected_rag_chunks,
            source_history=conversation_history,
            source_memories=memories,
            source_rag_chunks=rag_chunks,
        ),
    )


def _fit_items(
    items: list[dict[str, Any]],
    token_budget: int,
    formatter: Callable[[list[dict[str, Any]]], str],
) -> list[dict[str, Any]]:
    if token_budget <= 0:
        return []

    selected: list[dict[str, Any]] = []
    for item in items:
        candidate = [*selected, item]
        if estimate_tokens(formatter(candidate)) <= token_budget:
            selected.append(item)
    return selected


def _fit_summary(summary: dict[str, Any], token_budget: int) -> str:
    if token_budget <= 0:
        return ""
    lines = _format_summary_lines(summary)
    if len(lines) == 1:
        return ""

    selected: list[str] = []
    for line in lines:
        candidate = "\n".join([*selected, line])
        if estimate_tokens(candidate) <= token_budget:
            selected.append(line)
            continue

        truncated = _truncate_line_for_block(selected, line, token_budget)
        if truncated:
            selected.append(truncated)
        break

    if len(selected) == 1:
        return ""
    return "\n".join(selected)


def _fit_history(history: list[dict[str, Any]], token_budget: int) -> list[dict[str, str]]:
    if token_budget <= 0:
        return []

    selected_reversed: list[dict[str, str]] = []
    used_tokens = 0
    for item in reversed(history):
        message = _public_history_message(item)
        if message is None:
            continue
        cost = estimate_tokens(message["role"]) + estimate_tokens(message["content"])
        if used_tokens + cost > token_budget:
            break
        selected_reversed.append(message)
        used_tokens += cost

    return list(reversed(selected_reversed))


def estimate_tokens(text: str) -> int:
    ascii_run = 0
    tokens = 0
    for char in text:
        if _is_cjk(char):
            tokens += _ascii_run_tokens(ascii_run) + 1
            ascii_run = 0
        elif char.isspace():
            tokens += _ascii_run_tokens(ascii_run)
            ascii_run = 0
        else:
            ascii_run += 1
    return tokens + _ascii_run_tokens(ascii_run)


def _rank_memories(memories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        _dict_items(memories),
        key=lambda item: _number(item.get("importance", item.get("priority"))),
        reverse=True,
    )


def _rank_rag_chunks(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(_dict_items(chunks), key=lambda item: _number(item.get("score")), reverse=True)


def _format_summary_block(summary: dict[str, Any]) -> str:
    lines = _format_summary_lines(summary)
    if len(lines) == 1:
        return ""
    return "\n".join(lines)


def _format_summary_lines(summary: dict[str, Any]) -> list[str]:
    lines = ["【对话摘要】"]
    conversation_summary = _string(summary.get("conversation_summary"))
    if conversation_summary:
        lines.append(conversation_summary)

    for label, field_name in (
        ("用户画像", "user_profile"),
        ("稳定偏好", "stable_preferences"),
        ("当前目标", "current_goals"),
        ("未解决问题", "open_questions"),
        ("重要事件", "important_events"),
    ):
        values = _string_list(summary.get(field_name))
        if values:
            lines.append(f"{label}：" + "；".join(values))
    return lines


def _truncate_line_for_block(base_lines: list[str], line: str, token_budget: int) -> str:
    best = ""
    for char in line:
        candidate = best + char
        block = "\n".join([*base_lines, candidate])
        if estimate_tokens(block) > token_budget:
            break
        best = candidate

    if not best:
        return ""
    if len(best) < len(line):
        with_suffix = best + "..."
        if estimate_tokens("\n".join([*base_lines, with_suffix])) <= token_budget:
            return with_suffix
    return best


def _build_report(
    *,
    budget: ContextBudget,
    system_content: str,
    summary_block: str,
    selected_history: list[dict[str, str]],
    selected_memories: list[dict[str, Any]],
    selected_rag_chunks: list[dict[str, Any]],
    source_history: list[dict[str, Any]],
    source_memories: list[dict[str, Any]],
    source_rag_chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    history_tokens = sum(
        estimate_tokens(item["role"]) + estimate_tokens(item["content"])
        for item in selected_history
    )
    memory_block = format_memory_block(selected_memories)
    rag_block = format_rag_block(selected_rag_chunks)
    return {
        "budget_tokens": {
            "summary": budget.summary_tokens,
            "history": budget.history_tokens,
            "memory": budget.memory_tokens,
            "rag": budget.rag_tokens,
        },
        "used_tokens": {
            "system": estimate_tokens(system_content),
            "summary": estimate_tokens(summary_block) if summary_block else 0,
            "history": history_tokens,
            "memory": estimate_tokens(memory_block),
            "rag": estimate_tokens(rag_block),
        },
        "included": {
            "summary": bool(summary_block),
            "history_messages": len(selected_history),
            "memories": len(selected_memories),
            "rag_chunks": len(selected_rag_chunks),
        },
        "dropped": {
            "history_messages": max(0, len(source_history) - len(selected_history)),
            "memories": max(0, len(source_memories) - len(selected_memories)),
            "rag_chunks": max(0, len(source_rag_chunks) - len(selected_rag_chunks)),
        },
    }


def _dict_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in items if isinstance(item, dict)]


def _public_history_message(item: Any) -> dict[str, str] | None:
    if not isinstance(item, dict):
        return None
    role = item.get("role")
    content = item.get("content")
    if role not in {"user", "assistant"}:
        return None
    if not isinstance(content, str) or not content.strip():
        return None
    return {"role": role, "content": content.strip()}


def _required_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _number(value: Any) -> float:
    if isinstance(value, int | float):
        return float(value)
    return 0.0


def _string(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def _ascii_run_tokens(length: int) -> int:
    if length <= 0:
        return 0
    return ceil(length / 4)
