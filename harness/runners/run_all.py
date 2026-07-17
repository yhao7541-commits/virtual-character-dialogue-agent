"""Run harness suites and write reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.agent.orchestrator import AgentOrchestrator
from harness.runners.run_memory_eval import run_memory_eval
from harness.runners.run_rag_eval import run_rag_eval
from harness.runners.run_skill_eval import run_skill_routing_eval


def run_all(
    suite: str = "all",
    *,
    agent: Any | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    resolved_agent = agent or AgentOrchestrator()
    selected_suites = _selected_suites(suite)
    reports = {}

    if "memory" in selected_suites:
        reports["memory"] = run_memory_eval(resolved_agent)
    if "rag" in selected_suites:
        reports["rag"] = run_rag_eval(resolved_agent)
    if "skill_routing" in selected_suites:
        reports["skill_routing"] = run_skill_routing_eval(resolved_agent)

    scores = {name: report["score"] for name, report in reports.items()}
    failed_cases = [
        f"{name}:{case_id}"
        for name, report in reports.items()
        for case_id in report.get("failed_cases", [])
    ]
    report = {
        "suite": suite,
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
        return {"memory", "rag", "skill_routing"}
    if suite in {"memory", "rag", "skill_routing"}:
        return {suite}
    raise ValueError(f"Unknown harness suite: {suite}")


if __name__ == "__main__":
    run_all()

