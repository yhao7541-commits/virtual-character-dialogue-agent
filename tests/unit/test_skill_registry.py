import asyncio

import pytest
from pydantic import BaseModel, Field

from app.api.schemas import SkillTraceItem
from app.skills.base import Skill
from app.skills.registry import SkillRegistry, build_default_registry


class UppercaseInput(BaseModel):
    text: str = Field(..., min_length=1)


class EchoSkill(Skill):
    name = "echo"
    description = "Echo the input payload."

    async def run(self, input_data: dict) -> dict:
        return {"echo": input_data}


class SpacedEchoSkill(Skill):
    name = " Echo "
    description = "Echo with non-normalized metadata."

    async def run(self, input_data: dict) -> dict:
        return {"echo": input_data}


class UppercaseSkill(Skill):
    name = "text.uppercase"
    description = "Uppercase text."
    input_schema = UppercaseInput

    async def run(self, input_data: dict) -> dict:
        return {"text": str(input_data["text"]).upper()}


class BadReturnSkill(Skill):
    name = "bad.return"
    description = "Return an invalid payload."

    async def run(self, input_data: dict) -> dict:
        return "not a dict"  # type: ignore[return-value]


class FailingSkill(Skill):
    name = "fail"
    description = "Raise an exception."

    async def run(self, input_data: dict) -> dict:
        raise RuntimeError("upstream unavailable with sensitive debug details")


def test_register_and_get_skill_by_name() -> None:
    registry = SkillRegistry()
    skill = EchoSkill()

    registry.register(skill)

    assert registry.get("echo") is skill


def test_register_normalizes_skill_name_for_lookup_and_list_output() -> None:
    registry = SkillRegistry()
    skill = SpacedEchoSkill()

    registry.register(skill)

    assert registry.get(" echo ") is skill
    assert registry.get("ECHO") is skill
    assert registry.list_skills() == [
        {"name": "echo", "description": "Echo with non-normalized metadata."}
    ]


def test_register_rejects_duplicate_skill_name() -> None:
    registry = SkillRegistry()
    registry.register(EchoSkill())

    with pytest.raises(ValueError, match="Skill already registered: echo"):
        registry.register(EchoSkill())


def test_register_rejects_duplicate_after_normalizing_skill_name() -> None:
    registry = SkillRegistry()
    registry.register(EchoSkill())

    with pytest.raises(ValueError, match="Skill already registered: echo"):
        registry.register(SpacedEchoSkill())


def test_get_unknown_skill_reports_skill_name() -> None:
    registry = SkillRegistry()

    with pytest.raises(ValueError, match="Skill not registered: missing.skill"):
        registry.get("missing.skill")


def test_call_runs_skill_with_input_data() -> None:
    registry = SkillRegistry()
    registry.register(UppercaseSkill())

    result = asyncio.run(registry.call("text.uppercase", {"text": "hello"}))

    assert result["output"] == {"text": "HELLO"}
    assert SkillTraceItem.model_validate(result["trace"]).skill == "text.uppercase"
    assert result["trace"]["status"] == "ok"
    assert result["trace"]["summary"] == {"output_keys": ["text"]}


def test_call_validates_skill_input_schema() -> None:
    registry = SkillRegistry()
    registry.register(UppercaseSkill())

    result = asyncio.run(registry.call("text.uppercase", {"text": ""}))

    assert result["output"] == {}
    assert SkillTraceItem.model_validate(result["trace"]).status == "error"
    assert "String should have at least 1 character" in result["trace"]["error"]


def test_call_checks_input_data_is_dict_before_skill_execution() -> None:
    registry = SkillRegistry()
    registry.register(EchoSkill())

    result = asyncio.run(registry.call("echo", "not a dict"))  # type: ignore[arg-type]

    assert result["output"] == {}
    assert SkillTraceItem.model_validate(result["trace"]).status == "error"
    assert result["trace"]["error"] == "TypeError: Skill input_data must be a dict"


def test_call_unknown_skill_reports_skill_name() -> None:
    registry = SkillRegistry()

    result = asyncio.run(registry.call("missing.skill", {}))

    assert result["output"] == {}
    assert SkillTraceItem.model_validate(result["trace"]).skill == "missing.skill"
    assert result["trace"]["status"] == "error"
    assert result["trace"]["error"] == "ValueError: Skill not registered: missing.skill"


def test_call_requires_skill_to_return_dict() -> None:
    registry = SkillRegistry()
    registry.register(BadReturnSkill())

    result = asyncio.run(registry.call("bad.return", {}))

    assert result["output"] == {}
    assert SkillTraceItem.model_validate(result["trace"]).status == "error"
    assert result["trace"]["error"] == "TypeError: Skill bad.return must return a dict"


def test_call_wraps_skill_exceptions_as_error_trace() -> None:
    registry = SkillRegistry()
    registry.register(FailingSkill())

    result = asyncio.run(registry.call("fail", {}))

    assert result["output"] == {}
    assert SkillTraceItem.model_validate(result["trace"]).status == "error"
    assert result["trace"]["error"] == "RuntimeError: upstream unavailable with sensitive debug details"


def test_list_skills_returns_public_metadata_in_registration_order() -> None:
    registry = SkillRegistry()
    registry.register(EchoSkill())
    registry.register(UppercaseSkill())

    assert registry.list_skills() == [
        {"name": "echo", "description": "Echo the input payload."},
        {"name": "text.uppercase", "description": "Uppercase text."},
    ]


def test_register_requires_skill_instance() -> None:
    registry = SkillRegistry()

    with pytest.raises(TypeError, match="Expected Skill instance"):
        registry.register(object())  # type: ignore[arg-type]


def test_build_default_registry_registers_builtin_skills() -> None:
    registry = build_default_registry({})

    assert isinstance(registry, SkillRegistry)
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
