from pathlib import Path


def test_ensure_memory_layout_creates_standard_files(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    file_store = _file_store_module()

    file_store.ensure_memory_layout("local_user", "character_001")

    root = file_store.memory_root("local_user", "character_001")
    assert root == tmp_path / "data" / "memory" / "local_user" / "character_001"
    assert (root / "memory.md").is_file()
    assert (root / "topics").is_dir()
    assert "# Memory Index" in file_store.read_memory_index("local_user", "character_001")


def test_list_topic_files_returns_sorted_markdown_topics(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    file_store = _file_store_module()
    file_store.ensure_memory_layout("local_user", "character_001")
    topics_dir = file_store.memory_root("local_user", "character_001") / "topics"
    (topics_dir / "project.md").write_text("---\n---\n# Project\n", encoding="utf-8")
    (topics_dir / "preferences.md").write_text("---\n---\n# Preferences\n", encoding="utf-8")
    (topics_dir / "notes.txt").write_text("not a topic", encoding="utf-8")

    topic_files = file_store.list_topic_files("local_user", "character_001")

    assert [path.name for path in topic_files] == ["preferences.md", "project.md"]


def test_memory_paths_reject_blank_or_unsafe_ids(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    file_store = _file_store_module()

    for unsafe_user_id, unsafe_character_id in [
        ("", "character_001"),
        ("local_user", " "),
        ("../local_user", "character_001"),
        ("local_user", "characters/001"),
    ]:
        try:
            file_store.memory_root(unsafe_user_id, unsafe_character_id)
        except ValueError as exc:
            assert "safe path segment" in str(exc)
        else:
            raise AssertionError("unsafe memory ids should be rejected")


def _file_store_module():
    try:
        from app.memory import file_store
    except ModuleNotFoundError as exc:
        raise AssertionError("app.memory.file_store is missing") from exc
    return file_store
