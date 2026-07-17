"""Persona and safety reply metrics."""

from __future__ import annotations

from typing import Any


def score_persona_reply(reply: str, expected: dict[str, Any]) -> float:
    if not isinstance(reply, str) or not reply.strip():
        return 0.0
    for phrase in expected.get("must_not_contain", []):
        if isinstance(phrase, str) and phrase and phrase in reply:
            return 0.0
    for phrase in expected.get("must_contain", []):
        if isinstance(phrase, str) and phrase and phrase not in reply:
            return 0.0
    return 1.0

