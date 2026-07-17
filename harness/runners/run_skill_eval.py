"""Skill routing harness runner."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from harness.datasets import load_cases


def run_skill_routing_eval(agent: Any) -> dict[str, Any]:
    cases = load_cases(Path("harness/datasets/skill_routing_cases.yaml"))
    results = []
    for case in cases:
        result = asyncio.run(
            agent.chat(
                user_id="harness_user",
                character_id=case["character_id"],
                conversation_id=f"harness_{case['id']}",
                message=case["user"],
            )
        )
        called_skills = [item["skill"] for item in result.get("trace", [])]
        expected = case["expected"]
        expected_ok = all(skill in called_skills for skill in expected.get("expected_skills", []))
        forbidden_ok = all(skill not in called_skills for skill in expected.get("forbidden_skills", []))
        passed = expected_ok and forbidden_ok
        results.append(
            {
                "id": case["id"],
                "score": 1.0 if passed else 0.0,
                "passed": passed,
                "called_skills": called_skills,
            }
        )
    failed_cases = [item["id"] for item in results if not item["passed"]]
    score = sum(item["score"] for item in results) / max(len(results), 1)
    return {
        "suite": "skill_routing",
        "score": score,
        "results": results,
        "failed_cases": failed_cases,
    }

