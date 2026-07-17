import asyncio
from pathlib import Path

from app.memory.file_store import ensure_memory_layout
from app.skills.registry import build_default_registry


def test_default_registry_exposes_memory_search_and_write(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ensure_memory_layout("local_user", "character_001")
    registry = build_default_registry({})

    write_result = asyncio.run(
        registry.call(
            "memory.write",
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "user_message": "请记住：我希望技术讨论直接、严谨。",
                "assistant_reply": "好的。",
            },
        )
    )
    search_result = asyncio.run(
        registry.call(
            "memory.search",
            {
                "user_id": "local_user",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "query": "严谨 技术讨论 偏好",
            },
        )
    )

    assert write_result["trace"]["status"] == "ok"
    assert write_result["output"]["saved"][0]["status"] == "created"
    assert search_result["trace"]["status"] == "ok"
    assert search_result["output"]["topics"][0]["content"].startswith("# 用户偏好")
    assert "用户希望技术讨论直接" in search_result["output"]["context"]

