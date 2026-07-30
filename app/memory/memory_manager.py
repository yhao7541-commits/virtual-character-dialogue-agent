"""High-level file-backed memory operations."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.paths import data_dir
from app.memory.file_store import (
    ensure_memory_layout,
    list_topic_files,
    memory_root,
    user_memory_root,
)
from app.memory.frontmatter import (
    format_frontmatter,
    parse_frontmatter,
    validate_topic_frontmatter,
)

INDEX_VERSION = 1
_SESSION_CONTEXT: dict[str, tuple[str, str]] = {}


def rebuild_index(user_id: str, character_id: str) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    root = memory_root(user_id, character_id)
    topics = []

    for topic_path in list_topic_files(user_id, character_id):
        topic = _topic_index_entry(root, topic_path)
        if topic is not None:
            topics.append(topic)

    index = {"version": INDEX_VERSION, "topics": topics}
    _write_json(root / "index.json", index)
    return index


def load_index(user_id: str, character_id: str) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    index_path = memory_root(user_id, character_id) / "index.json"
    if not index_path.exists():
        return rebuild_index(user_id, character_id)

    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return rebuild_index(user_id, character_id)

    if not isinstance(data, dict) or data.get("version") != INDEX_VERSION:
        return rebuild_index(user_id, character_id)
    if not isinstance(data.get("topics"), list):
        return rebuild_index(user_id, character_id)
    return data


def load_session_state(
    user_id: str,
    character_id: str,
    conversation_id: str,
) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    _SESSION_CONTEXT[conversation_id] = (user_id, character_id)
    state_path = memory_root(user_id, character_id) / "session_state.json"

    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            state = _new_session_state(conversation_id)
    else:
        state = _new_session_state(conversation_id)

    if not isinstance(state, dict) or state.get("conversation_id") != conversation_id:
        state = _new_session_state(conversation_id)

    _write_json(state_path, state)
    return state


def mark_topics_loaded(conversation_id: str, paths: list[str]) -> None:
    context = _SESSION_CONTEXT.get(conversation_id)
    if context is None:
        raise ValueError("call load_session_state before mark_topics_loaded")

    user_id, character_id = context
    state = load_session_state(user_id, character_id, conversation_id)
    state["current_turn"] = int(state.get("current_turn", 0)) + 1
    loaded_topics = state.setdefault("loaded_topics", {})

    for path in paths:
        topic_state = loaded_topics.setdefault(
            path,
            {"last_loaded_turn": 0, "load_count": 0},
        )
        topic_state["last_loaded_turn"] = state["current_turn"]
        topic_state["load_count"] = int(topic_state.get("load_count", 0)) + 1

    _write_json(memory_root(user_id, character_id) / "session_state.json", state)


def list_memories(user_id: str, character_id: str) -> dict[str, Any]:
    from app.memory.file_store import read_memory_index

    return {
        "memory_index": read_memory_index(user_id, character_id),
        "topics": load_index(user_id, character_id).get("topics", []),
    }


def delete_memory_topic(user_id: str, character_id: str, topic_path: str) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    root = memory_root(user_id, character_id)
    resolved_topic_path = _resolve_topic_path(root, topic_path)
    if not resolved_topic_path.exists():
        raise ValueError(f"Memory topic not found: {topic_path}")

    resolved_topic_path.unlink()
    _remove_memory_index_entry(root / "memory.md", topic_path)
    rebuild_index(user_id, character_id)
    return {"deleted": True, "topic_path": topic_path}


def get_memory_topic(
    user_id: str,
    character_id: str,
    topic_path: str,
) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    root = memory_root(user_id, character_id)
    resolved_topic_path = _resolve_topic_path(root, topic_path)
    if not resolved_topic_path.exists():
        raise ValueError(f"Memory topic not found: {topic_path}")
    data, body = parse_frontmatter(resolved_topic_path.read_text(encoding="utf-8"))
    topic = validate_topic_frontmatter(data)
    return {
        "path": topic_path,
        "name": topic["name"],
        "description": topic["description"],
        "type": topic["type"],
        "keywords": topic["keywords"],
        "priority": topic["priority"],
        "updated_at": str(data.get("updated_at") or ""),
        "content": body.strip(),
    }


def update_memory_topic(
    user_id: str,
    character_id: str,
    topic_path: str,
    *,
    description: str,
    content: str,
) -> dict[str, Any]:
    description = _editable_text(description, "description", max_length=4000)
    content = _editable_text(content, "content", max_length=12000)
    ensure_memory_layout(user_id, character_id)
    root = memory_root(user_id, character_id)
    resolved_topic_path = _resolve_topic_path(root, topic_path)
    if not resolved_topic_path.exists():
        raise ValueError(f"Memory topic not found: {topic_path}")

    data, _body = parse_frontmatter(resolved_topic_path.read_text(encoding="utf-8"))
    validate_topic_frontmatter(data)
    data["description"] = description
    data["updated_at"] = datetime.now(UTC).isoformat()
    resolved_topic_path.write_text(
        format_frontmatter(data, content),
        encoding="utf-8",
    )
    rebuild_index(user_id, character_id)
    return get_memory_topic(user_id, character_id, topic_path)


def delete_character_memory(user_id: str, character_id: str) -> bool:
    root = memory_root(user_id, character_id)
    if not root.exists():
        return False
    resolved_root = root.resolve()
    resolved_memory_base = (data_dir() / "memory").resolve()
    try:
        resolved_root.relative_to(resolved_memory_base)
    except ValueError as exc:
        raise ValueError("Memory path must stay within the configured memory directory") from exc
    shutil.rmtree(resolved_root)
    return True


def delete_user_memory(user_id: str) -> bool:
    root = user_memory_root(user_id)
    if not root.exists():
        return False
    resolved_root = root.resolve()
    resolved_memory_base = (data_dir() / "memory").resolve()
    try:
        resolved_root.relative_to(resolved_memory_base)
    except ValueError as exc:
        raise ValueError("Memory path must stay within the configured memory directory") from exc
    shutil.rmtree(resolved_root)
    return True


def _topic_index_entry(root: Path, topic_path: Path) -> dict[str, Any] | None:
    try:
        data, _body = parse_frontmatter(topic_path.read_text(encoding="utf-8"))
        topic = validate_topic_frontmatter(data)
    except ValueError:
        return None

    return {
        "path": topic_path.relative_to(root).as_posix(),
        "name": topic["name"],
        "description": topic["description"],
        "type": topic["type"],
        "keywords": topic["keywords"],
        "priority": topic["priority"],
        "updated_at": str(topic.get("updated_at", "") or ""),
    }


def _new_session_state(conversation_id: str) -> dict[str, Any]:
    return {
        "conversation_id": conversation_id,
        "current_turn": 0,
        "loaded_topics": {},
    }


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _resolve_topic_path(root: Path, topic_path: str) -> Path:
    if not isinstance(topic_path, str) or not topic_path.startswith("topics/"):
        raise ValueError("topic_path must start with topics/")
    if ".." in Path(topic_path).parts:
        raise ValueError("topic_path must not contain parent traversal")
    resolved_root = root.resolve()
    resolved_topic = (root / topic_path).resolve()
    try:
        resolved_topic.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("topic_path must stay within memory root") from exc
    return resolved_topic


def _remove_memory_index_entry(memory_index_path: Path, topic_path: str) -> None:
    lines = memory_index_path.read_text(encoding="utf-8").splitlines()
    kept_lines = [line for line in lines if topic_path not in line]
    memory_index_path.write_text("\n".join(kept_lines).rstrip() + "\n", encoding="utf-8")


def _editable_text(value: str, field_name: str, *, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} is too long")
    return cleaned
