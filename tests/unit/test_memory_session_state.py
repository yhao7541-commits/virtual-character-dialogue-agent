from pathlib import Path

from app.memory.file_store import ensure_memory_layout, memory_root


def test_session_state_initializes_for_conversation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")

    state = _memory_manager().load_session_state(
        "local_user",
        "character_001",
        "conversation_001",
    )

    assert state == {
        "conversation_id": "conversation_001",
        "current_turn": 0,
        "loaded_topics": {},
    }
    assert (memory_root("local_user", "character_001") / "session_state.json").is_file()


def test_mark_topics_loaded_records_turn_and_count(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    memory_manager = _memory_manager()
    memory_manager.load_session_state("local_user", "character_001", "conversation_001")

    memory_manager.mark_topics_loaded("conversation_001", ["topics/preferences.md"])
    memory_manager.mark_topics_loaded("conversation_001", ["topics/preferences.md"])
    state = memory_manager.load_session_state("local_user", "character_001", "conversation_001")

    loaded_topic = state["loaded_topics"]["topics/preferences.md"]
    assert state["current_turn"] == 2
    assert loaded_topic["last_loaded_turn"] == 2
    assert loaded_topic["load_count"] == 2


def test_mark_topics_loaded_rejects_unknown_conversation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    try:
        _memory_manager().mark_topics_loaded("missing_conversation", ["topics/preferences.md"])
    except ValueError as exc:
        assert "load_session_state" in str(exc)
    else:
        raise AssertionError("unknown conversation should be rejected")


def _memory_manager():
    try:
        from app.memory import memory_manager
    except ImportError as exc:
        raise AssertionError("app.memory.memory_manager is missing") from exc
    return memory_manager

