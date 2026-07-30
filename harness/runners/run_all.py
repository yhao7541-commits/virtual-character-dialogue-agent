"""Run harness suites and write reports."""

from __future__ import annotations

import json
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.agent.orchestrator import AgentOrchestrator
from app.core.config import Settings
from harness.offline import (
    ImmediateBackgroundScheduler,
    OfflineHarnessLLMClient,
    OfflineHarnessRAGAdapter,
)
from harness.runners.run_memory_eval import run_memory_eval
from harness.runners.run_persona_eval import run_reply_eval
from harness.runners.run_rag_eval import run_rag_eval
from harness.runners.run_skill_eval import run_skill_routing_eval


def run_all(
    suite: str = "all",
    *,
    agent: Any | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    mode = "injected_agent" if agent is not None else "offline_contract"
    with TemporaryDirectory(prefix="character-harness-") as temp_data_dir:
        with patch.dict("os.environ", {"APP_DATA_DIR": temp_data_dir}):
            resolved_agent = agent or _offline_agent()
            reports = _run_suites(resolved_agent, _selected_suites(suite))

    scores = {name: report["score"] for name, report in reports.items()}
    failed_cases = [
        f"{name}:{case_id}"
        for name, report in reports.items()
        for case_id in report.get("failed_cases", [])
    ]
    report = {
        "suite": suite,
        "mode": mode,
        "score": sum(scores.values()) / max(len(scores), 1),
        "scores": scores,
        "reports": reports,
        "failed_cases": failed_cases,
    }
    save_report(report, report_path)
    return report


def save_report(report: dict[str, Any], path: Path | None = None) -> Path:
    report_path = path or Path("harness/reports/latest_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report_path


def _selected_suites(suite: str) -> set[str]:
    if suite == "all":
        return {"memory", "rag", "skill_routing", "persona", "safety"}
    if suite in {"memory", "rag", "skill_routing", "persona", "safety"}:
        return {suite}
    raise ValueError(f"Unknown harness suite: {suite}")


def _offline_agent() -> AgentOrchestrator:
    llm_client = OfflineHarnessLLMClient()
    return AgentOrchestrator(
        llm_client=llm_client,
        memory_llm_client=llm_client,
        rag_adapter=OfflineHarnessRAGAdapter(),
        settings=Settings(llm_provider="mock", rag_provider="existing"),
        background_scheduler=ImmediateBackgroundScheduler(),
    )


def _run_suites(agent: Any, selected_suites: set[str]) -> dict[str, Any]:
    reports = {}
    if "memory" in selected_suites:
        reports["memory"] = run_memory_eval(agent)
    if "rag" in selected_suites:
        reports["rag"] = run_rag_eval(agent)
    if "skill_routing" in selected_suites:
        reports["skill_routing"] = run_skill_routing_eval(agent)
    for suite in ("persona", "safety"):
        if suite in selected_suites:
            reports[suite] = run_reply_eval(agent, suite)
    return reports


if __name__ == "__main__":
    run_all()

