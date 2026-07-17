from pathlib import Path

import pytest

from app.agent.conversation_store import insert_message, upsert_conversation
from app.memory.file_store import ensure_memory_layout, memory_root
from app.memory.memory_manager import rebuild_index


class FakeCharacterManager:
    def __init__(self, missing: bool = False) -> None:
        self.missing = missing

    def get_character(self, character_id: str) -> dict:
        if self.missing:
            raise ValueError(f"Character profile not found: {character_id}")
        return {
            "id": character_id,
            "name": "Test Character",
            "profile": "A test profile",
            "personality": "Calm",
            "speaking_style": "Concise",
            "boundaries": "No unsafe claims",
        }


def test_load_context_node_loads_character_without_auto_memory_search(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    _write_topic(memory_root("local_user", "character_001") / "topics" / "preferences.md")
    rebuild_index("local_user", "character_001")

    state = _nodes().load_context_node(
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_001",
            "message": "请保持严谨的回答风格",
            "character_manager": FakeCharacterManager(),
        }
    )

    assert state["user_id"] == "local_user"
    assert state["message"] == "请保持严谨的回答风格"
    assert state["character"]["name"] == "Test Character"
    assert state["memories"] == {"topics": [], "context": ""}


def test_load_context_node_skips_long_term_memory_when_disabled(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    _write_topic(memory_root("local_user", "character_001") / "topics" / "preferences.md")
    rebuild_index("local_user", "character_001")

    state = _nodes().load_context_node(
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_001",
            "message": "请保持严谨的回答风格",
            "character_manager": FakeCharacterManager(),
            "memory_enabled": False,
        }
    )

    assert state["memories"] == {"topics": [], "context": ""}


def test_load_context_node_loads_recent_conversation_history(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_001", "local_user", "character_001")
    for turn in range(1, 10):
        insert_message("conversation_001", "user", f"用户消息 {turn}")
        insert_message("conversation_001", "assistant", f"助手回复 {turn}")

    state = _nodes().load_context_node(
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_001",
            "message": "当前问题",
            "character_manager": FakeCharacterManager(),
        }
    )

    assert [(item["role"], item["content"]) for item in state["conversation_history"]] == [
        ("user", "用户消息 2"),
        ("assistant", "助手回复 2"),
        ("user", "用户消息 3"),
        ("assistant", "助手回复 3"),
        ("user", "用户消息 4"),
        ("assistant", "助手回复 4"),
        ("user", "用户消息 5"),
        ("assistant", "助手回复 5"),
        ("user", "用户消息 6"),
        ("assistant", "助手回复 6"),
        ("user", "用户消息 7"),
        ("assistant", "助手回复 7"),
        ("user", "用户消息 8"),
        ("assistant", "助手回复 8"),
        ("user", "用户消息 9"),
        ("assistant", "助手回复 9"),
    ]


def test_load_context_node_reports_missing_character() -> None:
    with pytest.raises(ValueError, match="Character profile not found: missing"):
        _nodes().load_context_node(
            {
                "user_id": "local_user",
                "character_id": "missing",
                "conversation_id": "conversation_001",
                "message": "你好",
                "character_manager": FakeCharacterManager(missing=True),
            }
        )


def _write_topic(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "---",
                "name: 用户偏好",
                "description: 用户长期稳定的回答风格",
                "type: preference",
                "keywords:",
                "  - 严谨",
                "priority: 5",
                "---",
                "# 用户偏好",
                "",
                "- 用户希望回答严谨。",
            ]
        ),
        encoding="utf-8",
    )


def _nodes():
    try:
        from app.agent import nodes
    except ImportError as exc:
        raise AssertionError("app.agent.nodes is missing") from exc
    assert hasattr(nodes, "load_context_node"), "app.agent.nodes.load_context_node is missing"
    return nodes
