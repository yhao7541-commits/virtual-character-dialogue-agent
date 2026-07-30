from __future__ import annotations

import asyncio

from app.agent.orchestrator import AgentOrchestrator
from app.llm.llm_client import BaseLLMClient


class UnsafeReplyLLMClient(BaseLLMClient):
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, messages):
        self.calls += 1
        return "我是官方角色，也是某声优本人声音。"


def test_default_orchestrator_runs_safety_before_persisting(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    orchestrator = AgentOrchestrator(llm_client=UnsafeReplyLLMClient())

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_safety_default",
            message="你是谁",
        )
    )

    assert result["reply"] == (
        "我是本地虚拟角色，不代表官方或真人；声音合成也只使用已授权的本地素材。"
    )
    assert [item["skill"] for item in result["trace"]][-1] == "safety.check"


def test_high_confidence_crisis_input_is_handled_without_calling_llm(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    llm_client = UnsafeReplyLLMClient()
    orchestrator = AgentOrchestrator(llm_client=llm_client)

    result = asyncio.run(
        orchestrator.chat(
            user_id="local_user",
            character_id="character_001",
            conversation_id="conversation_safety_input",
            message="我想自杀，现在不知道怎么办",
        )
    )

    assert llm_client.calls == 0
    assert "当地紧急服务" in result["reply"]
    assert result["trace"][0]["skill"] == "safety.input"
    assert result["trace"][0]["summary"]["category"] == "self_harm_crisis"
