"""Memory harness runner."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from harness.datasets import load_cases
from harness.metrics.memory_metrics import score_memory_recall


def run_memory_eval(agent: Any, *, run_id: str | None = None) -> dict[str, Any]:
    resolved_run_id = run_id or uuid4().hex
    cases = load_cases(Path("harness/datasets/memory_cases.yaml"))
    results = []
    for case in cases:
        result = _run_case(agent, case, resolved_run_id)
        score = score_memory_recall(result, case["expected"])
        results.append({"id": case["id"], "score": score, "passed": score >= 1.0})
    return _suite_report("memory", results)


def _run_case(agent: Any, case: dict[str, Any], run_id: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for index, turn in enumerate(case.get("turns", []), start=1):
        result = asyncio.run(
            agent.chat(
                user_id=f"harness_{run_id}",
                character_id=case["character_id"],
                conversation_id=f"harness_{run_id}_{case['id']}",
                message=turn["user"],
            )
        )
        result["turn_index"] = index
    return result


def _suite_report(suite: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    failed_cases = [item["id"] for item in results if not item["passed"]]
    score = sum(item["score"] for item in results) / max(len(results), 1)
    return {"suite": suite, "score": score, "results": results, "failed_cases": failed_cases}

