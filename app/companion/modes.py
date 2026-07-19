"""Support-mode classification and deterministic selection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol, cast

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.llm.llm_client import BaseLLMClient

SupportMode = Literal["listen", "comfort", "problem_solve", "neutral"]
UserSupportMode = Literal["listen", "comfort", "problem_solve"]
ClassifierSource = Literal["explicit_text", "inferred"]
SupportModeSource = Literal[
    "request_override",
    "explicit_text",
    "inferred",
    "preference_fallback",
    "error_fallback",
]

_SUPPORT_MODES = {"listen", "comfort", "problem_solve", "neutral"}
_USER_SUPPORT_MODES = {"listen", "comfort", "problem_solve"}
_CLASSIFIER_SOURCES = {"explicit_text", "inferred"}
_EXPECTED_FIELDS = {"mode", "emotion", "confidence", "source"}


@dataclass(frozen=True)
class SupportModeClassification:
    mode: SupportMode
    emotion: str | None
    confidence: float
    source: SupportModeSource


class SupportModeClassifier(Protocol):
    def classify(self, user_text: str) -> SupportModeClassification:
        """Classify one user message without generating a reply."""


class SupportModeClassificationError(ValueError):
    """Raised when a classifier response does not match the contract."""


class LLMSupportModeClassifier:
    def __init__(self, llm_client: BaseLLMClient) -> None:
        self.llm_client = llm_client

    def classify(self, user_text: str) -> SupportModeClassification:
        messages = [
            SystemMessage(
                content=(
                    "Classify the user's requested support style. Return only one JSON object "
                    'with exactly: {"mode":"listen|comfort|problem_solve|neutral",'
                    '"emotion":string|null,"confidence":number 0..1,'
                    '"source":"explicit_text|inferred"}. '
                    "Use explicit_text only when the user directly asks for a support style."
                )
            ),
            HumanMessage(content=_required_user_text(user_text)),
        ]
        try:
            payload = json.loads(
                self.llm_client.generate(messages),
                object_pairs_hook=_unique_json_object,
            )
            return _parse_classification(payload)
        except SupportModeClassificationError:
            raise
        except Exception as exc:
            raise SupportModeClassificationError(
                "Support mode classification failed"
            ) from exc


def select_support_mode(
    user_text: str,
    *,
    request_override: str | None,
    saved_preference: str | None,
    classifier: SupportModeClassifier,
    settings: Settings,
) -> SupportModeClassification:
    """Resolve support mode using the approved deterministic priority order."""
    text = _required_user_text(user_text)
    if request_override is not None:
        if request_override not in _USER_SUPPORT_MODES:
            raise ValueError("request override must be listen, comfort, or problem_solve")
        return SupportModeClassification(
            mode=cast(SupportMode, request_override),
            emotion=None,
            confidence=1.0,
            source="request_override",
        )

    try:
        classified = classifier.classify(text)
        _validate_classifier_result(classified)
    except Exception:
        return SupportModeClassification(
            mode="listen",
            emotion=None,
            confidence=0.0,
            source="error_fallback",
        )

    if classified.source == "explicit_text":
        return classified
    if classified.confidence >= settings.support_mode_confidence_threshold:
        return classified
    if saved_preference is not None:
        if saved_preference not in _USER_SUPPORT_MODES:
            raise ValueError("saved preference must be listen, comfort, or problem_solve")
        return SupportModeClassification(
            mode=cast(SupportMode, saved_preference),
            emotion=classified.emotion,
            confidence=classified.confidence,
            source="preference_fallback",
        )

    fallback_mode: SupportMode = (
        classified.mode if classified.mode in {"neutral", "listen"} else "listen"
    )
    return SupportModeClassification(
        mode=fallback_mode,
        emotion=classified.emotion,
        confidence=classified.confidence,
        source="inferred",
    )


def _parse_classification(payload: object) -> SupportModeClassification:
    if not isinstance(payload, dict) or set(payload) != _EXPECTED_FIELDS:
        raise SupportModeClassificationError("Support mode classification failed")

    mode = payload["mode"]
    emotion = payload["emotion"]
    confidence = payload["confidence"]
    source = payload["source"]
    if mode not in _SUPPORT_MODES:
        raise SupportModeClassificationError("Support mode classification failed")
    if emotion is not None and (
        not isinstance(emotion, str) or not emotion.strip()
    ):
        raise SupportModeClassificationError("Support mode classification failed")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise SupportModeClassificationError("Support mode classification failed")
    if source not in _CLASSIFIER_SOURCES:
        raise SupportModeClassificationError("Support mode classification failed")

    return SupportModeClassification(
        mode=cast(SupportMode, mode),
        emotion=emotion.strip() if isinstance(emotion, str) else None,
        confidence=float(confidence),
        source=cast(ClassifierSource, source),
    )


def _validate_classifier_result(result: SupportModeClassification) -> None:
    _parse_classification(
        {
            "mode": result.mode,
            "emotion": result.emotion,
            "confidence": result.confidence,
            "source": result.source,
        }
    )


def _required_user_text(user_text: str) -> str:
    if not isinstance(user_text, str) or not user_text.strip():
        raise ValueError("user text must be a non-empty string")
    return user_text.strip()


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result
