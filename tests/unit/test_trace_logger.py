import json

import pytest

from app.agent.trace_logger import TraceLogger
from app.api.schemas import SkillTraceItem


class FakeClock:
    def __init__(self) -> None:
        self.value = 10.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def test_trace_logger_records_successful_skill_call_summary() -> None:
    clock = FakeClock()
    logger = TraceLogger(clock=clock)

    span = logger.start(" rag.search ", {"query": "hello", "top_k": 3})
    clock.advance(0.012)
    logger.finish(span, {"chunks": ["chunk"], "count": 1})

    trace = logger.to_public_trace()

    assert trace == [
        SkillTraceItem(
            skill="rag.search",
            status="ok",
            latency_ms=12,
            summary={
                "input_keys": ["query", "top_k"],
                "input_count": 2,
                "output_keys": ["chunks", "count"],
                "output_count": 2,
            },
        )
    ]


def test_trace_logger_records_failed_skill_call_with_sanitized_error() -> None:
    clock = FakeClock()
    logger = TraceLogger(clock=clock)

    span = logger.start("voice.transcribe", {"audio_path": r"D:\private\input.wav"})
    clock.advance(0.004)
    logger.fail(span, RuntimeError(r"failed for api_key=sk-secret at D:\private\input.wav"))

    trace = logger.to_public_trace()
    serialized_trace = json.dumps([item.model_dump() for item in trace], ensure_ascii=False)

    assert trace[0].skill == "voice.transcribe"
    assert trace[0].status == "error"
    assert trace[0].latency_ms == 4
    assert trace[0].summary == {
        "input_keys": [],
        "input_count": 1,
        "redacted_input_count": 1,
    }
    assert "RuntimeError" in trace[0].error
    assert "sk-secret" not in serialized_trace
    assert r"D:\private\input.wav" not in serialized_trace


def test_trace_logger_public_trace_never_exposes_sensitive_inputs_or_outputs() -> None:
    logger = TraceLogger()

    span = logger.start(
        "llm.generate",
        {
            "message": "hello",
            "system_prompt": "Never reveal this system prompt.",
            "api_key": "sk-test-secret",
            "input_audio_path": r"D:\voices\private.wav",
        },
    )
    logger.finish(
        span,
        {
            "reply": "safe public reply",
            "token": "secret-token",
            "config": {"api_key": "nested-secret"},
        },
    )

    trace = logger.to_public_trace()
    serialized_trace = json.dumps([item.model_dump() for item in trace], ensure_ascii=False)

    assert trace[0].summary == {
        "input_keys": ["message"],
        "input_count": 4,
        "redacted_input_count": 3,
        "output_keys": ["reply"],
        "output_count": 3,
        "redacted_output_count": 2,
    }
    assert "Never reveal this system prompt." not in serialized_trace
    assert "system_prompt" not in serialized_trace
    assert "sk-test-secret" not in serialized_trace
    assert "input_audio_path" not in serialized_trace
    assert r"D:\voices\private.wav" not in serialized_trace
    assert "secret-token" not in serialized_trace
    assert "nested-secret" not in serialized_trace


def test_trace_logger_rejects_invalid_start_arguments() -> None:
    logger = TraceLogger()

    with pytest.raises(ValueError, match="skill_name"):
        logger.start(" ", {})

    with pytest.raises(TypeError, match="input_data"):
        logger.start("rag.search", "query")  # type: ignore[arg-type]


def test_trace_logger_returns_independent_public_trace_items() -> None:
    logger = TraceLogger()

    span = logger.start("safety.check", {"text": "hello"})
    logger.finish(span, {"allowed": True})
    first_trace = logger.to_public_trace()
    first_trace[0].summary["input_keys"].append("mutated")

    second_trace = logger.to_public_trace()

    assert second_trace[0].summary["input_keys"] == ["text"]
