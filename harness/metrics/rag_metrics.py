"""RAG harness metrics."""

from __future__ import annotations

from typing import Any


def score_rag_trigger(trace: list[dict[str, Any]], expected: dict[str, Any]) -> float:
    if not expected.get("rag_used", False):
        return 1.0
    return 1.0 if _has_successful_rag(trace) else 0.0


def score_rag_suppression(trace: list[dict[str, Any]], expected: dict[str, Any]) -> float:
    if expected.get("rag_used", True):
        return 1.0
    return 0.0 if _has_successful_rag(trace) else 1.0


def _has_successful_rag(trace: list[dict[str, Any]]) -> bool:
    return any(item.get("skill") == "rag.search" and item.get("status") == "ok" for item in trace)

