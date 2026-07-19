import json
from dataclasses import FrozenInstanceError

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.companion.modes import (
    LLMSupportModeClassifier,
    SupportModeClassification,
    SupportModeClassificationError,
    select_support_mode,
)
from app.core.config import Settings


class RecordingClassifier:
    def __init__(
        self,
        result: SupportModeClassification | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result
        self.error = error
        self.calls: list[str] = []

    def classify(self, user_text: str) -> SupportModeClassification:
        self.calls.append(user_text)
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


class StaticLLMClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls = []

    def generate(self, messages):
        self.calls.append(messages)
        return self.response


def _classification(
    mode: str,
    *,
    confidence: float = 0.9,
    source: str = "inferred",
    emotion: str | None = None,
) -> SupportModeClassification:
    return SupportModeClassification(
        mode=mode,
        emotion=emotion,
        confidence=confidence,
        source=source,
    )


def test_request_override_wins_without_calling_classifier() -> None:
    classifier = RecordingClassifier(_classification("comfort"))

    result = select_support_mode(
        "我今天很累",
        request_override="problem_solve",
        saved_preference="listen",
        classifier=classifier,
        settings=Settings(),
    )

    assert result == SupportModeClassification(
        mode="problem_solve",
        emotion=None,
        confidence=1.0,
        source="request_override",
    )
    assert classifier.calls == []


def test_request_override_rejects_neutral() -> None:
    with pytest.raises(ValueError, match="request override"):
        select_support_mode(
            "随便聊聊",
            request_override="neutral",
            saved_preference=None,
            classifier=RecordingClassifier(_classification("neutral")),
            settings=Settings(),
        )


def test_explicit_text_wins_even_below_threshold() -> None:
    classifier = RecordingClassifier(
        _classification("listen", confidence=0.1, source="explicit_text", emotion="难过")
    )

    result = select_support_mode(
        "你先听我说",
        request_override=None,
        saved_preference="comfort",
        classifier=classifier,
        settings=Settings(support_mode_confidence_threshold=0.65),
    )

    assert result.mode == "listen"
    assert result.source == "explicit_text"
    assert result.confidence == 0.1
    assert result.emotion == "难过"


def test_inferred_at_threshold_is_kept() -> None:
    classifier = RecordingClassifier(_classification("comfort", confidence=0.65))

    result = select_support_mode(
        "今天有点难受",
        request_override=None,
        saved_preference="listen",
        classifier=classifier,
        settings=Settings(support_mode_confidence_threshold=0.65),
    )

    assert result.mode == "comfort"
    assert result.source == "inferred"


def test_low_confidence_uses_saved_preference() -> None:
    classifier = RecordingClassifier(_classification("problem_solve", confidence=0.64))

    result = select_support_mode(
        "最近事情很多",
        request_override=None,
        saved_preference="comfort",
        classifier=classifier,
        settings=Settings(support_mode_confidence_threshold=0.65),
    )

    assert result.mode == "comfort"
    assert result.source == "preference_fallback"
    assert result.confidence == 0.64


@pytest.mark.parametrize(
    ("classified_mode", "expected_mode"),
    [("neutral", "neutral"), ("listen", "listen"), ("comfort", "listen")],
)
def test_low_confidence_without_preference_has_locked_fallback(
    classified_mode: str,
    expected_mode: str,
) -> None:
    classifier = RecordingClassifier(_classification(classified_mode, confidence=0.2))

    result = select_support_mode(
        "说不清楚",
        request_override=None,
        saved_preference=None,
        classifier=classifier,
        settings=Settings(support_mode_confidence_threshold=0.65),
    )

    assert result.mode == expected_mode
    assert result.source == "inferred"


def test_classifier_error_falls_back_to_listen() -> None:
    result = select_support_mode(
        "我想说点事",
        request_override=None,
        saved_preference="comfort",
        classifier=RecordingClassifier(error=RuntimeError("provider down")),
        settings=Settings(),
    )

    assert result == SupportModeClassification(
        mode="listen",
        emotion=None,
        confidence=0.0,
        source="error_fallback",
    )


def test_classification_is_immutable() -> None:
    result = _classification("listen")

    with pytest.raises(FrozenInstanceError):
        result.mode = "comfort"  # type: ignore[misc]


def test_llm_classifier_builds_minimal_messages_and_parses_strict_json() -> None:
    client = StaticLLMClient(
        json.dumps(
            {
                "mode": "comfort",
                "emotion": "失落",
                "confidence": 0.8,
                "source": "inferred",
            },
            ensure_ascii=False,
        )
    )

    result = LLMSupportModeClassifier(client).classify("今天面试没过")

    assert result == _classification(
        "comfort",
        confidence=0.8,
        source="inferred",
        emotion="失落",
    )
    assert len(client.calls) == 1
    assert len(client.calls[0]) == 2
    assert isinstance(client.calls[0][0], SystemMessage)
    assert isinstance(client.calls[0][1], HumanMessage)
    assert client.calls[0][1].content == "今天面试没过"


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[]",
        '{"mode":"listen","emotion":null,"confidence":0.8}',
        '{"mode":"listen","emotion":null,"confidence":0.8,"source":"inferred","extra":1}',
        (
            '{"mode":"comfort","mode":"listen","emotion":null,'
            '"confidence":0.8,"source":"inferred"}'
        ),
        '{"mode":"unknown","emotion":null,"confidence":0.8,"source":"inferred"}',
        '{"mode":"listen","emotion":null,"confidence":"0.8","source":"inferred"}',
        '{"mode":"listen","emotion":null,"confidence":NaN,"source":"inferred"}',
        '{"mode":"listen","emotion":null,"confidence":1.1,"source":"inferred"}',
        '{"mode":"listen","emotion":[],"confidence":0.8,"source":"inferred"}',
        '{"mode":"listen","emotion":null,"confidence":0.8,"source":"request_override"}',
    ],
)
def test_llm_classifier_rejects_invalid_output_with_stable_error(payload: str) -> None:
    with pytest.raises(
        SupportModeClassificationError,
        match="^Support mode classification failed$",
    ):
        LLMSupportModeClassifier(StaticLLMClient(payload)).classify("测试")
