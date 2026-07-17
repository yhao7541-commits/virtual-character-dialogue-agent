"""Small keyword helpers for rule-based memory recall."""

from __future__ import annotations

import re

_COMMON_RECALL_TERMS = (
    "不喜欢",
    "喜欢",
    "希望",
    "不要",
    "偏好",
    "风格",
    "要求",
    "严谨",
    "简短",
    "直接",
    "回答",
    "吃",
    "喝",
    "用",
)
_QUESTION_WORDS = {"什么", "啥", "哪个", "哪些", "吗", "呢", "的", "了", "我", "用户"}
_PHRASE_PATTERN = r"[^，。！？!?、；;,\.\s]+"


def extract_recall_keywords(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []

    keywords: list[str] = []
    normalized = text.strip()

    for term in _COMMON_RECALL_TERMS:
        if term in normalized:
            _append_unique(keywords, term)

    if "爱" in normalized:
        _append_unique(keywords, "喜欢")

    for pattern in (
        rf"(?:喜欢吃|爱吃)({_PHRASE_PATTERN})",
        rf"(?:喜欢喝|爱喝)({_PHRASE_PATTERN})",
        rf"(?:喜欢|爱|不喜欢|希望|不要|请用)({_PHRASE_PATTERN})",
    ):
        for match in re.findall(pattern, normalized):
            for keyword in _phrase_keywords(match):
                _append_unique(keywords, keyword)

    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", normalized):
        _append_unique(keywords, token)

    return keywords


def _phrase_keywords(phrase: str) -> list[str]:
    cleaned = phrase.strip()
    if not cleaned or cleaned in _QUESTION_WORDS:
        return []

    keywords = []
    if cleaned.startswith(("吃", "喝", "用")) and len(cleaned) > 1:
        keywords.append(cleaned[0])
        cleaned = cleaned[1:]

    if cleaned and cleaned not in _QUESTION_WORDS:
        keywords.append(cleaned)
    return keywords


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values and value not in _QUESTION_WORDS:
        values.append(value)
