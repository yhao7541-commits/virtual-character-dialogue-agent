import json
from pathlib import Path

from app.agent.conversation_store import insert_message, load_recent_messages, upsert_conversation
from app.agent.orchestrator import AgentOrchestrator
from app.llm.llm_client import BaseLLMClient


class StaticLLMClient(BaseLLMClient):
    def generate(self, messages):
        return "持久化回复"


class ManualBackgroundScheduler:
    def __init__(self) -> None:
        self.tasks = []

    def schedule(self, func, *args, **kwargs) -> None:
        self.tasks.append((func, args, kwargs))


def test_chat_persists_user_and_assistant_messages(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    scheduler = ManualBackgroundScheduler()
    orchestrator = AgentOrchestrator(
        llm_client=StaticLLMClient(),
        background_scheduler=scheduler,
    )

    response = _run_chat(orchestrator)

    conversation_path = tmp_path / "data" / "conversations" / "conversation_001.json"
    payload = json.loads(conversation_path.read_text(encoding="utf-8"))
    assert payload["conversation_id"] == "conversation_001"
    assert payload["user_id"] == "local_user"
    assert payload["character_id"] == "character_001"
    assert [(item["role"], item["content"]) for item in payload["messages"]] == [
        ("user", "你好"),
        ("assistant", "持久化回复"),
    ]
    assert payload["messages"][1]["metadata"]["trace"] == response["trace"]
    assert response["reply"] == "持久化回复"
    assert response["rag_chunks"] == []
    assert response["memory_updates"] == {}
    assert len(scheduler.tasks) == 1


def test_load_recent_messages_returns_last_eight_turns(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_001", "local_user", "character_001")
    for turn in range(1, 10):
        insert_message("conversation_001", "user", f"用户消息 {turn}")
        insert_message("conversation_001", "assistant", f"助手回复 {turn}")

    messages = load_recent_messages("conversation_001", max_turns=8)

    assert [(item["role"], item["content"]) for item in messages] == [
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


def _run_chat(orchestrator: AgentOrchestrator) -> dict:
    import asyncio

    return asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_001",
            message="你好",
        )
    )
