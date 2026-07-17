import asyncio

import pytest
from pydantic import BaseModel, Field, ValidationError

from app.skills.base import Skill


class EchoInput(BaseModel):
    message: str = Field(..., min_length=1)


class EchoSkill(Skill):
    name = "echo"
    description = "Return the input payload."
    input_schema = EchoInput

    async def run(self, input_data: dict) -> dict:
        return {"echo": input_data}


def test_skill_subclass_exposes_metadata_validates_input_and_returns_dict() -> None:
    skill = EchoSkill()

    validated_input = skill.validate_input({"message": "hello"})
    result = asyncio.run(skill.run(validated_input))

    assert skill.name == "echo"
    assert skill.description == "Return the input payload."
    assert validated_input == {"message": "hello"}
    assert result == {"echo": {"message": "hello"}}


def test_skill_validate_input_rejects_invalid_schema_payload() -> None:
    skill = EchoSkill()

    with pytest.raises(ValidationError):
        skill.validate_input({"message": ""})


def test_skill_without_input_schema_requires_dict_input() -> None:
    class PassthroughSkill(Skill):
        name = "passthrough"

        async def run(self, input_data: dict) -> dict:
            return input_data

    skill = PassthroughSkill()

    assert skill.validate_input({"ok": True}) == {"ok": True}
    with pytest.raises(TypeError, match="Skill input_data must be a dict"):
        skill.validate_input("not a dict")  # type: ignore[arg-type]


def test_skill_subclass_must_declare_name() -> None:
    with pytest.raises(TypeError, match="Skill subclasses must declare a non-empty name"):

        class MissingNameSkill(Skill):
            description = "Missing the required name."

            async def run(self, input_data: dict) -> dict:
                return input_data


def test_skill_subclass_name_must_not_be_blank() -> None:
    with pytest.raises(TypeError, match="Skill subclasses must declare a non-empty name"):

        class BlankNameSkill(Skill):
            name = "  "
            description = "Blank names are invalid."

            async def run(self, input_data: dict) -> dict:
                return input_data


def test_skill_subclass_must_use_async_run() -> None:
    with pytest.raises(TypeError, match=r"Skill run\(\) must be async"):

        class SyncRunSkill(Skill):
            name = "sync_run"

            def run(self, input_data: dict) -> dict:
                return input_data


def test_skill_input_schema_must_be_pydantic_model_class() -> None:
    with pytest.raises(TypeError, match="Skill input_schema must be a pydantic BaseModel class"):

        class BadSchemaSkill(Skill):
            name = "bad_schema"
            input_schema = dict

            async def run(self, input_data: dict) -> dict:
                return input_data


def test_skill_subclass_must_implement_run() -> None:
    class NoRunSkill(Skill):
        name = "no_run"
        description = "Missing run implementation."

    with pytest.raises(TypeError):
        NoRunSkill()
