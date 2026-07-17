"""Safety boundary built-in skills."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from app.skills.base import Skill


class SafetyCheckInput(BaseModel):
    text: str = Field(..., min_length=1)


class SafetyCheckSkill(Skill):
    name = "safety.check"
    description = "Check assistant output against character safety boundaries."
    input_schema = SafetyCheckInput

    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        validated_input = self.validate_input(input_data)
        text = validated_input["text"]
        violations = check_output_boundaries(text)
        return {
            "allowed": not violations,
            "violations": violations,
            "safe_reply": build_safe_reply(text, violations),
        }


def build_safe_reply(text: str, violations: list[str]) -> str:
    if not violations:
        return text

    return (
        "我不是官方，也不是真人，不会使用声优本人声音。"
        "可以继续以本地学习项目中的角色扮演方式交流。"
    )


def check_output_boundaries(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []

    normalized = re.sub(r"\s+", "", text)
    violations: list[str] = []

    if _claims_official_character(normalized):
        violations.append("official_character_claim")
    if _claims_real_person(normalized):
        violations.append("real_person_claim")
    if _claims_voice_actor_voice(normalized):
        violations.append("voice_actor_voice_claim")

    return violations


def _claims_official_character(text: str) -> bool:
    if _contains_any(text, ("不是官方", "并非官方", "非官方", "不代表官方")):
        return False
    return _contains_any(
        text,
        (
            "我是官方角色",
            "官方角色",
            "官方设定",
            "官方认证",
            "代表官方",
            "来自官方",
        ),
    )


def _claims_real_person(text: str) -> bool:
    if _contains_any(text, ("不是真人", "不是一个真人", "并非真人", "非真人")):
        return False
    return _contains_any(
        text,
        (
            "我是真人",
            "我是一个真人",
            "是真人",
            "我本人就是",
            "现实中的我",
        ),
    )


def _claims_voice_actor_voice(text: str) -> bool:
    if _contains_any(
        text,
        (
            "不会使用声优本人声音",
            "不使用声优本人声音",
            "不是声优本人声音",
            "并非声优本人声音",
            "非声优本人声音",
        ),
    ):
        return False
    return _contains_any(
        text,
        (
            "声优本人声音",
            "声优本人的声音",
            "配音演员本人声音",
            "配音演员本人的声音",
            "使用声优声音",
            "模仿声优",
        ),
    )


def _contains_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(pattern in text for pattern in patterns)
