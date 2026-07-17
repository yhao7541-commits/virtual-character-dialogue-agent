"""Latency aggregation for public skill traces."""

from __future__ import annotations

from typing import Any


def collect_latency(trace: list[dict[str, Any]]) -> dict[str, Any]:
    by_skill: dict[str, int] = {}
    total_ms = 0
    for item in trace:
        skill = item.get("skill")
        latency_ms = item.get("latency_ms", 0)
        if not isinstance(skill, str) or not isinstance(latency_ms, int | float):
            continue
        by_skill[skill] = by_skill.get(skill, 0) + int(latency_ms)
        total_ms += int(latency_ms)
    return {
        "total_ms": total_ms,
        "avg_ms": int(total_ms / len(trace)) if trace else 0,
        "by_skill": by_skill,
    }

