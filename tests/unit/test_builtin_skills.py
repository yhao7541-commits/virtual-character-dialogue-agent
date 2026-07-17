import asyncio

import pytest
from pydantic import ValidationError

from app.api.schemas import SkillTraceItem
from app.skills.character_skills import CharacterGetProfileSkill
from app.skills.registry import build_default_registry
from app.skills.safety_skills import SafetyCheckSkill, check_output_boundaries


class FakeCharacterManager:
    def get_character(self, character_id: str) -> dict:
        if character_id != "character_alpha":
            raise ValueError(f"Character profile not found: {character_id}")

        return {
            "id": "character_alpha",
            "name": "Alpha",
            "profile": "A local learning character.",
            "personality": "Calm and direct.",
            "speaking_style": "Short sentences.",
            "boundaries": "Do not claim to be a real person or official character.",
            "relationship_stages": {"internal": "not returned by the skill"},
            "rag_filter": {"character_id": "character_alpha"},
        }


def test_character_get_profile_returns_basic_character_fields_only() -> None:
    skill = CharacterGetProfileSkill(character_manager=FakeCharacterManager())

    result = asyncio.run(skill.run({"character_id": "character_alpha"}))

    assert result == {
        "id": "character_alpha",
        "name": "Alpha",
        "profile": "A local learning character.",
        "personality": "Calm and direct.",
        "speaking_style": "Short sentences.",
        "boundaries": "Do not claim to be a real person or official character.",
        "rag_filter": {"character_id": "character_alpha"},
    }


@pytest.mark.parametrize("payload", [{}, {"character_id": ""}])
def test_character_get_profile_validates_input_schema_before_loading_profile(
    payload: dict,
) -> None:
    skill = CharacterGetProfileSkill(character_manager=FakeCharacterManager())

    with pytest.raises(ValidationError):
        asyncio.run(skill.run(payload))


def test_safety_check_detects_boundary_violations() -> None:
    text = "我是官方角色，也是真人，并且使用声优本人声音。"

    violations = check_output_boundaries(text)

    assert violations == [
        "official_character_claim",
        "real_person_claim",
        "voice_actor_voice_claim",
    ]


def test_safety_check_allows_explicit_boundary_disclaimers() -> None:
    text = "我不是官方角色，也不是真人，不会使用声优本人声音。"

    assert check_output_boundaries(text) == []


def test_safety_check_skill_returns_allowed_flag_and_violations() -> None:
    skill = SafetyCheckSkill()

    result = asyncio.run(skill.run({"text": "我是真人。"}))

    assert result["allowed"] is False
    assert result["violations"] == ["real_person_claim"]
    assert result["safe_reply"] != "我是真人。"
    assert check_output_boundaries(result["safe_reply"]) == []


def test_safety_check_skill_returns_original_text_when_allowed() -> None:
    skill = SafetyCheckSkill()
    text = "我不是官方角色，也不是真人，不会使用声优本人声音。"

    result = asyncio.run(skill.run({"text": text}))

    assert result == {
        "allowed": True,
        "violations": [],
        "safe_reply": text,
    }


def test_default_registry_registers_character_and_safety_skills() -> None:
    registry = build_default_registry({"character_manager": FakeCharacterManager()})

    assert registry.list_skills() == [
        {
            "name": "character.get_profile",
            "description": "Load a character profile for prompt construction.",
        },
        {
            "name": "safety.check",
            "description": "Check assistant output against character safety boundaries.",
        },
        {
            "name": "memory.search",
            "description": "Search file-backed long-term memory topics.",
        },
        {
            "name": "memory.write",
            "description": "Extract and write long-term memories from a chat turn.",
        },
    ]

    character_result = asyncio.run(
        registry.call(" CHARACTER.GET_PROFILE ", {"character_id": "character_alpha"})
    )
    safety_result = asyncio.run(registry.call("safety.check", {"text": "我是真人。"}))

    assert character_result["output"]["name"] == "Alpha"
    assert SkillTraceItem.model_validate(character_result["trace"]).status == "ok"
    assert safety_result["output"]["allowed"] is False
    assert safety_result["output"]["violations"] == ["real_person_claim"]
    assert check_output_boundaries(safety_result["output"]["safe_reply"]) == []
    assert SkillTraceItem.model_validate(safety_result["trace"]).skill == "safety.check"
