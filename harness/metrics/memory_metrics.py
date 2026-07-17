"""Memory harness metrics."""

from __future__ import annotations

from typing import Any


def score_memory_recall(result: dict[str, Any], expected: dict[str, Any]) -> float:
    content = _joined_result_text(result)
    expected_terms = expected.get("contains", [])
    if not content or not expected_terms:
        return 0.0
    matches = sum(1 for term in expected_terms if isinstance(term, str) and term in content)
    return matches / max(len(expected_terms), 1)


def _joined_result_text(result: dict[str, Any]) -> str:
    parts = []
    for key in ("reply", "context"):
        value = result.get(key)
        if isinstance(value, str):
            parts.append(value)
    return "\n".join(parts)

