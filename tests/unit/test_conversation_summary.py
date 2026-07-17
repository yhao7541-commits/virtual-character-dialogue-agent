import json

from langchain_core.messages import BaseMessage

from app.agent.conversation_store import insert_message, upsert_conversation
from app.agent.conversation_summary import (
    conversation_summary_path,
    load_conversation_summary,
    update_conversation_summary,
)


class RecordingLLMClient:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[list[BaseMessage]] = []

    def generate(self, messages: list[BaseMessage]) -> str:
        self.calls.append(messages)
        return self.reply


def test_load_conversation_summary_returns_structured_default(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)

    summary = load_conversation_summary("conversation_001")

    assert summary["conversation_id"] == "conversation_001"
    assert summary["summarized_message_count"] == 0
    assert summary["summary"] == {
        "user_profile": [],
        "stable_preferences": [],
        "current_goals": [],
        "open_questions": [],
        "important_events": [],
        "conversation_summary": "",
    }


def test_update_conversation_summary_writes_llm_rolling_summary_file(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_001", "local_user", "character_001")
    for turn in range(1, 10):
        insert_message("conversation_001", "user", f"用户消息 {turn}")
        insert_message("conversation_001", "assistant", f"助手回复 {turn}")

    llm_client = RecordingLLMClient(
        json.dumps(
            {
                "user_profile": ["用户正在测试摘要"],
                "stable_preferences": ["用户偏好直接回答"],
                "current_goals": ["实现上下文压缩"],
                "open_questions": [],
                "important_events": ["第一轮已经被摘要"],
                "conversation_summary": "用户和助手完成了第一轮上下文压缩讨论。",
            },
            ensure_ascii=False,
        )
    )

    result = update_conversation_summary(
        "conversation_001",
        llm_client=llm_client,
        keep_recent_turns=8,
    )

    summary_path = conversation_summary_path("conversation_001")
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert result["status"] == "updated"
    assert payload["summarized_message_count"] == 2
    assert payload["summary"]["conversation_summary"] == "用户和助手完成了第一轮上下文压缩讨论。"
    assert "用户消息 1" in llm_client.calls[0][-1].content
    assert "用户消息 2" not in llm_client.calls[0][-1].content


def test_update_conversation_summary_accepts_fenced_json_reply(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_001", "local_user", "character_001")
    for turn in range(1, 10):
        insert_message("conversation_001", "user", f"用户消息 {turn}")
        insert_message("conversation_001", "assistant", f"助手回复 {turn}")

    llm_client = RecordingLLMClient(
        "```json\n"
        + json.dumps(
            {
                "user_profile": [],
                "stable_preferences": [],
                "current_goals": ["测试 fenced JSON 摘要解析"],
                "open_questions": [],
                "important_events": [],
                "conversation_summary": "早期对话已被摘要。",
            },
            ensure_ascii=False,
        )
        + "\n```"
    )

    result = update_conversation_summary(
        "conversation_001",
        llm_client=llm_client,
        keep_recent_turns=8,
    )

    payload = json.loads(conversation_summary_path("conversation_001").read_text(encoding="utf-8"))
    assert result["status"] == "updated"
    assert payload["summary"]["conversation_summary"] == "早期对话已被摘要。"


def test_update_conversation_summary_skips_when_recent_window_not_exceeded(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    upsert_conversation("conversation_001", "local_user", "character_001")
    for turn in range(1, 9):
        insert_message("conversation_001", "user", f"用户消息 {turn}")
        insert_message("conversation_001", "assistant", f"助手回复 {turn}")

    llm_client = RecordingLLMClient("{}")

    result = update_conversation_summary(
        "conversation_001",
        llm_client=llm_client,
        keep_recent_turns=8,
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "recent window not exceeded"
    assert llm_client.calls == []
