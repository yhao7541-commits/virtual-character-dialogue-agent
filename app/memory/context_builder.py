"""Build model-facing memory context blocks."""

from __future__ import annotations

from typing import Any


def build_memory_context(always_load: list[str], topics: list[dict[str, Any]]) -> str:
    lines = ["【长期记忆】"]

    for topic in sorted(topics, key=lambda item: int(item.get("priority", 0))):
        content = _clean_text(topic.get("content"))
        if not content:
            continue
        name = _clean_text(topic.get("name")) or "Memory Topic"
        lines.extend([f"## {name}", content])

    fixed_memories = [_clean_text(item) for item in always_load]
    fixed_memories = [item for item in fixed_memories if item]
    if fixed_memories:
        lines.append("## Always Load")
        lines.extend(f"- {item}" for item in fixed_memories)

    if len(lines) == 1:
        lines.append("无可用记忆。")
    return "\n".join(lines)


def _clean_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""

