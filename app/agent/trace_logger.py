"""Public trace logging utilities for agent and skill calls."""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Callable, Literal

from app.api.schemas import SkillTraceItem


Clock = Callable[[], float]
TraceStatus = Literal["ok", "error", "skipped"]

_SENSITIVE_KEY_PARTS = (
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "system_prompt",
    "prompt",
    "audio_path",
    "path",
    "config",
)


@dataclass(frozen=True)
class TraceSpan:
    skill_name: str
    started_at: float
    input_summary: dict[str, Any]


class TraceLogger:
    def __init__(self, clock: Clock = perf_counter) -> None:
        self._clock = clock
        self._records: list[dict[str, Any]] = []

    def start(self, skill_name: str, input_data: dict[str, Any]) -> TraceSpan:
        normalized_skill_name = _normalize_skill_name(skill_name)
        if not isinstance(input_data, dict):
            raise TypeError("TraceLogger input_data must be a dict")

        return TraceSpan(
            skill_name=normalized_skill_name,
            started_at=self._clock(),
            input_summary=_summarize_mapping(input_data, label="input"),
        )

    def finish(self, span: TraceSpan, output: dict[str, Any]) -> None:
        if not isinstance(output, dict):
            raise TypeError("TraceLogger output must be a dict")

        self._records.append(
            _build_record(
                span=span,
                status="ok",
                ended_at=self._clock(),
                summary={
                    **span.input_summary,
                    **_summarize_mapping(output, label="output"),
                },
            )
        )

    def fail(self, span: TraceSpan, error: Exception) -> None:
        self._records.append(
            _build_record(
                span=span,
                status="error",
                ended_at=self._clock(),
                summary=span.input_summary,
                error=_brief_error(error),
            )
        )

    def to_public_trace(self) -> list[SkillTraceItem]:
        return [SkillTraceItem.model_validate(deepcopy(record)) for record in self._records]


def _build_record(
    *,
    span: TraceSpan,
    status: TraceStatus,
    ended_at: float,
    summary: dict[str, Any],
    error: str | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "skill": span.skill_name,
        "status": status,
        "latency_ms": _latency_ms(span.started_at, ended_at),
        "summary": summary,
    }
    if error is not None:
        record["error"] = error
    return record


def _latency_ms(started_at: float, ended_at: float) -> int:
    return max(0, int(round((ended_at - started_at) * 1000)))


def _normalize_skill_name(skill_name: str) -> str:
    if not isinstance(skill_name, str) or not skill_name.strip():
        raise ValueError("TraceLogger skill_name must be a non-empty string")
    return skill_name.strip().lower()


def _summarize_mapping(data: dict[str, Any], *, label: str) -> dict[str, Any]:
    safe_keys = sorted(key for key in data if _is_public_key(key))
    redacted_count = len(data) - len(safe_keys)

    summary: dict[str, Any] = {
        f"{label}_keys": safe_keys,
        f"{label}_count": len(data),
    }
    if redacted_count:
        summary[f"redacted_{label}_count"] = redacted_count
    return summary


def _is_public_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False

    normalized_key = key.strip().lower()
    return bool(normalized_key) and not any(
        sensitive_part in normalized_key for sensitive_part in _SENSITIVE_KEY_PARTS
    )


def _brief_error(error: Exception) -> str:
    message = _sanitize_text(" ".join(str(error).strip().split()))
    if not message:
        return error.__class__.__name__
    return f"{error.__class__.__name__}: {message[:240]}"


def _sanitize_text(text: str) -> str:
    sanitized = re.sub(
        r"(?i)\b(api[_-]?key|token|secret|password)\s*[:=]\s*[^,\s;]+",
        r"\1=<redacted>",
        text,
    )
    sanitized = re.sub(r"sk-[A-Za-z0-9_-]{6,}", "<redacted>", sanitized)
    sanitized = re.sub(r"[A-Za-z]:\\[^\s,;]+", "<path>", sanitized)
    sanitized = re.sub(r"(?<!:)\/[^\s,;]+", "<path>", sanitized)
    return sanitized
