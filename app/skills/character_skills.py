"""Character-related built-in skills."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.characters.character_manager import CharacterManager
from app.skills.base import Skill


class CharacterProfileManager(Protocol):
    def get_character(self, character_id: str) -> dict[str, Any]:
        """Return one character profile."""


class CharacterGetProfileInput(BaseModel):
    character_id: str = Field(..., min_length=1)


class CharacterGetProfileSkill(Skill):
    name = "character.get_profile"
    description = "Load a character profile for prompt construction."
    input_schema = CharacterGetProfileInput

    def __init__(self, character_manager: CharacterProfileManager | None = None) -> None:
        self.character_manager = character_manager or CharacterManager()

    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        validated_input = self.validate_input(input_data)
        profile = self.character_manager.get_character(validated_input["character_id"])
        return _to_prompt_profile(profile)


def _to_prompt_profile(profile: dict[str, Any]) -> dict[str, Any]:
    safe_fields = (
        "id",
        "name",
        "profile",
        "personality",
        "speaking_style",
        "boundaries",
        "rag_filter",
    )
    return {field: deepcopy(profile[field]) for field in safe_fields if field in profile}
