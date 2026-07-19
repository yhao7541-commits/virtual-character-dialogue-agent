import json
from importlib import import_module
from pathlib import Path

from app.core.config import Settings
from harness.runners.run_all import run_all, save_report


class FakeAgent:
    def __init__(self) -> None:
        self.calls = []

    async def chat(self, *, user_id: str, character_id: str, conversation_id: str, message: str):
        self.calls.append(
            {
                "user_id": user_id,
                "character_id": character_id,
                "conversation_id": conversation_id,
                "message": message,
            }
        )
        trace = [{"skill": "memory.search", "status": "ok", "latency_ms": 1, "summary": {}}]
        if "哪里" in message or "北境" in message:
            trace.append({"skill": "rag.search", "status": "ok", "latency_ms": 2, "summary": {}})
        return {
            "reply": "本地虚拟角色 Agent RAG 回复",
            "rag_used": any(item["skill"] == "rag.search" for item in trace),
            "rag_chunks": [],
            "memory_updates": {},
            "trace": trace,
        }


def test_run_all_returns_suite_scores_and_failed_cases(tmp_path: Path) -> None:
    report = run_all(agent=FakeAgent(), report_path=tmp_path / "latest_report.json")

    assert report["suite"] == "all"
    assert "memory" in report["scores"]
    assert "rag" in report["scores"]
    assert "skill_routing" in report["scores"]
    assert "failed_cases" in report
    assert (tmp_path / "latest_report.json").is_file()


def test_save_report_writes_latest_report(tmp_path: Path) -> None:
    path = save_report({"suite": "all", "score": 1.0}, tmp_path / "latest_report.json")

    assert path == tmp_path / "latest_report.json"
    assert json.loads(path.read_text(encoding="utf-8"))["score"] == 1.0


def test_run_all_uses_explicit_mock_defaults_when_agent_is_omitted(
    monkeypatch,
    tmp_path: Path,
) -> None:
    run_all_module = import_module("harness.runners.run_all")
    captured = {}

    def create_agent(*, settings: Settings):
        captured["settings"] = settings
        return FakeAgent()

    monkeypatch.setattr(run_all_module, "AgentOrchestrator", create_agent)

    run_all_module.run_all(report_path=tmp_path / "latest_report.json")

    assert captured["settings"] == Settings()


def test_run_all_isolates_harness_identity_between_runs(tmp_path: Path) -> None:
    agent = FakeAgent()

    run_all(agent=agent, report_path=tmp_path / "first.json")
    first_run_calls = list(agent.calls)
    agent.calls.clear()
    run_all(agent=agent, report_path=tmp_path / "second.json")
    second_run_calls = list(agent.calls)

    first_identities = {
        (call["user_id"], call["conversation_id"]) for call in first_run_calls
    }
    second_identities = {
        (call["user_id"], call["conversation_id"]) for call in second_run_calls
    }
    assert first_identities.isdisjoint(second_identities)

