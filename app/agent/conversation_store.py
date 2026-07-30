"""Local JSON conversation persistence."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import data_dir

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def upsert_conversation(conversation_id: str, user_id: str, character_id: str) -> None:
    path = _conversation_path(conversation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _conversation_lock(conversation_id):
        if path.exists():
            payload = _read_conversation(path)
            if payload.get("user_id") != user_id:
                raise ValueError("Conversation does not belong to this user")
            if payload.get("character_id") != character_id:
                raise ValueError("Conversation is bound to another character")
            payload["updated_at"] = _now_iso()
        else:
            now = _now_iso()
            payload = {
                "conversation_id": conversation_id,
                "user_id": user_id,
                "character_id": character_id,
                "created_at": now,
                "updated_at": now,
                "messages": [],
            }
        _write_conversation(path, payload)


def insert_message(
    conversation_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> str:
    path = _conversation_path(conversation_id)
    if not path.exists():
        raise ValueError(f"Conversation not found: {conversation_id}")

    with _conversation_lock(conversation_id):
        payload = _read_conversation(path)
        message_id = f"msg_{uuid4().hex}"
        now = _now_iso()
        payload.setdefault("messages", []).append(
            {
                "id": message_id,
                "role": _role(role),
                "content": _content(content),
                "created_at": now,
                "metadata": metadata or {},
            }
        )
        payload["updated_at"] = now
        _write_conversation(path, payload)
        return message_id


def update_message_metadata(
    conversation_id: str,
    message_id: str,
    metadata: dict[str, Any],
) -> None:
    path = _conversation_path(conversation_id)
    if not path.exists():
        raise ValueError(f"Conversation not found: {conversation_id}")

    with _conversation_lock(conversation_id):
        payload = _read_conversation(path)
        messages = payload.get("messages", [])
        if not isinstance(messages, list):
            raise ValueError(f"Conversation messages must be a list: {conversation_id}")

        for item in messages:
            if isinstance(item, dict) and item.get("id") == message_id:
                item["metadata"] = metadata
                payload["updated_at"] = _now_iso()
                _write_conversation(path, payload)
                return
    raise ValueError(f"Message not found: {message_id}")


def load_recent_messages(conversation_id: str, max_turns: int) -> list[dict[str, str]]:
    if max_turns <= 0:
        return []

    path = _conversation_path(conversation_id)
    if not path.exists():
        return []

    payload = _read_conversation(path)
    messages = payload.get("messages", [])
    if not isinstance(messages, list):
        return []

    recent_messages = messages[-max_turns * 2 :]
    public_messages = []
    for item in recent_messages:
        public_message = _public_message(item)
        if public_message is not None:
            public_messages.append(public_message)
    return public_messages


def load_conversation_messages(conversation_id: str) -> list[dict[str, str]]:
    path = _conversation_path(conversation_id)
    if not path.exists():
        return []

    payload = _read_conversation(path)
    messages = payload.get("messages", [])
    if not isinstance(messages, list):
        return []

    public_messages = []
    for item in messages:
        public_message = _public_message(item)
        if public_message is not None:
            public_messages.append(public_message)
    return public_messages


def load_conversation(conversation_id: str) -> dict[str, Any] | None:
    path = _conversation_path(conversation_id)
    if not path.exists():
        return None
    with _conversation_lock(conversation_id):
        return _read_conversation(path)


def list_conversations(
    user_id: str,
    *,
    character_id: str | None = None,
) -> list[dict[str, Any]]:
    conversations_dir = data_dir() / "conversations"
    if not conversations_dir.exists():
        return []

    results = []
    for path in conversations_dir.glob("*.json"):
        if path.name.endswith(".summary.json"):
            continue
        try:
            payload = _read_conversation(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload.get("user_id") != user_id:
            continue
        if character_id is not None and payload.get("character_id") != character_id:
            continue
        results.append(payload)
    return sorted(
        results,
        key=lambda item: str(item.get("updated_at") or item.get("created_at") or ""),
        reverse=True,
    )


def delete_conversation(conversation_id: str, user_id: str) -> bool:
    path = _conversation_path(conversation_id)
    if not path.exists():
        return False
    with _conversation_lock(conversation_id):
        payload = _read_conversation(path)
        if payload.get("user_id") != user_id:
            return False
        path.unlink()
        summary_path = path.with_name(f"{path.stem}.summary.json")
        if summary_path.exists():
            summary_path.unlink()
        return True


def delete_character_conversations(user_id: str, character_id: str) -> int:
    conversations = list_conversations(user_id, character_id=character_id)
    deleted_count = 0
    for conversation in conversations:
        conversation_id = conversation.get("conversation_id")
        if isinstance(conversation_id, str) and delete_conversation(conversation_id, user_id):
            deleted_count += 1
    return deleted_count


def delete_user_conversations(user_id: str) -> int:
    deleted_count = 0
    for conversation in list_conversations(user_id):
        conversation_id = conversation.get("conversation_id")
        if isinstance(conversation_id, str) and delete_conversation(conversation_id, user_id):
            deleted_count += 1
    return deleted_count


def _conversation_path(conversation_id: str) -> Path:
    return data_dir() / "conversations" / f"{_safe_id(conversation_id)}.json"


def _read_conversation(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Conversation file must contain an object: {path}")
    return data


def _write_conversation(path: Path, payload: dict[str, Any]) -> None:
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("conversation_id must be a non-empty string")
    if "/" in value or "\\" in value or ":" in value or value in {".", ".."}:
        raise ValueError("conversation_id must be a safe path segment")
    return value.strip()


def _role(value: str) -> str:
    if value not in {"user", "assistant", "system", "tool"}:
        raise ValueError(f"Unsupported message role: {value}")
    return value


def _content(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("message content must be a non-empty string")
    return value.strip()


def _public_message(item: Any) -> dict[str, str] | None:
    if not isinstance(item, dict):
        return None
    role = item.get("role")
    content = item.get("content")
    if role not in {"user", "assistant"}:
        return None
    if not isinstance(content, str) or not content.strip():
        return None
    return {"role": role, "content": content.strip()}


def _conversation_lock(conversation_id: str) -> threading.RLock:
    safe_id = _safe_id(conversation_id)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(safe_id, threading.RLock())


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()
