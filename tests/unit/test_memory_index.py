import json
from pathlib import Path

from app.memory.file_store import ensure_memory_layout, memory_root


def test_rebuild_index_scans_valid_topic_frontmatter(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topics_dir = memory_root("local_user", "character_001") / "topics"
    _write_topic(
        topics_dir / "project.md",
        name="本地 Agent 项目",
        description="长期项目目标和架构决策",
        memory_type="project",
        keywords=["Agent", "长期记忆"],
        priority=5,
    )
    _write_topic(
        topics_dir / "invalid.md",
        name="缺字段",
        description="这个 topic 缺 keywords",
        memory_type="project",
        keywords=None,
        priority=3,
    )

    index = _memory_manager().rebuild_index("local_user", "character_001")

    assert index["version"] == 1
    assert index["topics"] == [
        {
            "path": "topics/project.md",
            "name": "本地 Agent 项目",
            "description": "长期项目目标和架构决策",
            "type": "project",
            "keywords": ["Agent", "长期记忆"],
            "priority": 5,
            "updated_at": "",
        }
    ]
    cached = json.loads(
        (memory_root("local_user", "character_001") / "index.json").read_text(encoding="utf-8")
    )
    assert cached == index


def test_load_index_rebuilds_missing_cache(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    _write_topic(
        memory_root("local_user", "character_001") / "topics" / "preferences.md",
        name="用户偏好",
        description="稳定交互偏好",
        memory_type="preference",
        keywords=["严谨"],
        priority=4,
    )

    index = _memory_manager().load_index("local_user", "character_001")

    assert index["topics"][0]["path"] == "topics/preferences.md"
    assert (memory_root("local_user", "character_001") / "index.json").is_file()


def test_rebuild_index_reflects_topic_markdown_changes(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topic_path = memory_root("local_user", "character_001") / "topics" / "project.md"
    _write_topic(
        topic_path,
        name="项目",
        description="旧描述",
        memory_type="project",
        keywords=["项目"],
        priority=3,
    )
    _memory_manager().rebuild_index("local_user", "character_001")
    _write_topic(
        topic_path,
        name="项目",
        description="新描述",
        memory_type="project",
        keywords=["项目"],
        priority=3,
    )

    index = _memory_manager().rebuild_index("local_user", "character_001")

    assert index["topics"][0]["description"] == "新描述"


def _write_topic(
    path: Path,
    *,
    name: str,
    description: str,
    memory_type: str,
    keywords: list[str] | None,
    priority: int,
) -> None:
    keyword_lines = ""
    if keywords is not None:
        keyword_lines = "keywords:\n" + "\n".join(f"  - {keyword}" for keyword in keywords)
    path.write_text(
        "\n".join(
            [
                "---",
                f"name: {name}",
                f"description: {description}",
                f"type: {memory_type}",
                keyword_lines,
                f"priority: {priority}",
                "---",
                f"# {name}",
                "",
                "- 记忆正文",
            ]
        ),
        encoding="utf-8",
    )


def _memory_manager():
    try:
        from app.memory import memory_manager
    except ImportError as exc:
        raise AssertionError("app.memory.memory_manager is missing") from exc
    return memory_manager
