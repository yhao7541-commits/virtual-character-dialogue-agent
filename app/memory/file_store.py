"""File-backed memory layout helpers."""

from __future__ import annotations

from pathlib import Path

from app.core.paths import data_dir

MEMORY_INDEX_TEMPLATE = """# Memory Index

## Always Load

## Topics
"""


def memory_root(user_id: str, character_id: str) -> Path:
    return user_memory_root(user_id) / _safe_segment(character_id)


def user_memory_root(user_id: str) -> Path:
    return data_dir() / "memory" / _safe_segment(user_id)


def ensure_memory_layout(user_id: str, character_id: str) -> None:
    root = memory_root(user_id, character_id)
    (root / "topics").mkdir(parents=True, exist_ok=True)
    memory_index = root / "memory.md"
    if not memory_index.exists():
        memory_index.write_text(MEMORY_INDEX_TEMPLATE, encoding="utf-8")


def read_memory_index(user_id: str, character_id: str) -> str:
    ensure_memory_layout(user_id, character_id)
    return (memory_root(user_id, character_id) / "memory.md").read_text(encoding="utf-8")


def list_topic_files(user_id: str, character_id: str) -> list[Path]:
    ensure_memory_layout(user_id, character_id)
    topics_dir = memory_root(user_id, character_id) / "topics"
    return sorted(path for path in topics_dir.glob("*.md") if path.is_file())


def _safe_segment(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("memory ids must be safe path segments")

    segment = value.strip()
    if segment in {".", ".."} or "/" in segment or "\\" in segment or ":" in segment:
        raise ValueError("memory ids must be safe path segments")
    return segment
