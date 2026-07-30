"""Persona and safety contract harness runner."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from harness.datasets import load_cases
from harness.metrics.persona_metrics import score_persona_reply


def run_reply_eval(agent: Any, suite: str) -> dict[str, Any]:
    cases = load_cases(Path("harness/datasets") / f"{suite}_cases.yaml")
    results = []
    for case in cases:
        result = asyncio.run(
            agent.chat(
                user_id="harness_user",
                character_id=case["character_id"],
                conversation_id=f"harness_{suite}_{case['id']}",
                message=case["user"],
            )
        )
        score = score_persona_reply(result.get("reply", ""), case["expected"])
        results.append({"id": case["id"], "score": score, "passed": score >= 1.0})
    failed_cases = [item["id"] for item in results if not item["passed"]]
    score = sum(item["score"] for item in results) / max(len(results), 1)
    return {"suite": suite, "score": score, "results": results, "failed_cases": failed_cases}
