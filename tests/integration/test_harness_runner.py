import json
from pathlib import Path

from harness.runners.run_all import run_all, save_report


class FakeAgent:
    async def chat(self, *, user_id: str, character_id: str, conversation_id: str, message: str):
        del user_id, character_id, conversation_id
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
    assert "persona" in report["scores"]
    assert "safety" in report["scores"]
    assert report["mode"] == "injected_agent"
    assert "failed_cases" in report
    assert (tmp_path / "latest_report.json").is_file()


def test_default_harness_runs_isolated_offline_contract(tmp_path: Path) -> None:
    report = run_all(report_path=tmp_path / "offline_report.json")

    assert report["mode"] == "offline_contract"
    assert report["score"] == 1.0
    assert report["failed_cases"] == []


def test_save_report_writes_latest_report(tmp_path: Path) -> None:
    path = save_report({"suite": "all", "score": 1.0}, tmp_path / "latest_report.json")

    assert path == tmp_path / "latest_report.json"
    assert json.loads(path.read_text(encoding="utf-8"))["score"] == 1.0

