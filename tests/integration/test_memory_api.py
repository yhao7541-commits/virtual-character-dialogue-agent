from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.memory.file_store import ensure_memory_layout, memory_root
from app.memory.memory_manager import rebuild_index


def test_memory_api_lists_index_and_topics(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    _write_topic(memory_root("local_user", "character_001") / "topics" / "preferences.md")
    rebuild_index("local_user", "character_001")
    client = TestClient(create_app())

    response = client.get(
        "/api/memory",
        params={"user_id": "local_user", "character_id": "character_001"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert "# Memory Index" in payload["memory_index"]
    assert payload["topics"][0]["path"] == "topics/preferences.md"
    assert payload["topics"][0]["name"] == "用户偏好"


def test_memory_api_deletes_topic_and_rebuilds_index(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    topic_path = memory_root("local_user", "character_001") / "topics" / "preferences.md"
    _write_topic(topic_path)
    rebuild_index("local_user", "character_001")
    client = TestClient(create_app())

    response = client.delete(
        "/api/memory/topics/topics/preferences.md",
        params={"user_id": "local_user", "character_id": "character_001"},
    )

    assert response.status_code == 200
    assert response.json() == {"deleted": True, "topic_path": "topics/preferences.md"}
    assert not topic_path.exists()
    list_response = client.get(
        "/api/memory",
        params={"user_id": "local_user", "character_id": "character_001"},
    )
    assert list_response.json()["topics"] == []


def _write_topic(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "---",
                "name: 用户偏好",
                "description: 用户长期稳定的交互偏好",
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

