"""RAG harness runner."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from harness.datasets import load_cases
from harness.metrics.rag_metrics import score_rag_suppression, score_rag_trigger


def run_rag_eval(agent: Any, *, run_id: str | None = None) -> dict[str, Any]:
    resolved_run_id = run_id or uuid4().hex
    cases = load_cases(Path("harness/datasets/rag_cases.yaml"))
    results = []
    for case in cases:
        result = asyncio.run(
            agent.chat(
                user_id=f"harness_{resolved_run_id}",
                character_id=case["character_id"],
                conversation_id=f"harness_{resolved_run_id}_{case['id']}",
                message=case["user"],
            )
        )
        expected = case["expected"]
        score = (
            score_rag_trigger(result.get("trace", []), expected)
            if expected.get("rag_used", False)
            else score_rag_suppression(result.get("trace", []), expected)
        )
        results.append({"id": case["id"], "score": score, "passed": score >= 1.0})
    failed_cases = [item["id"] for item in results if not item["passed"]]
    score = sum(item["score"] for item in results) / max(len(results), 1)
    return {"suite": "rag", "score": score, "results": results, "failed_cases": failed_cases}

