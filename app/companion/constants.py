"""Fixed production companion configuration."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.characters.character_manager import CharacterManager

COMPANION_ID = "character_001"
COMPANION_DISPLAY_NAME = "AI陪伴者"
COMPANION_PROFILE_SOURCE = "app/characters/profiles/character_001.json"


class CompanionConfigurationError(ValueError):
    """Raised when the fixed companion profile cannot be used."""


@dataclass(frozen=True)
class CompanionPersona:
    id: str
    display_name: str
    profile: str
    personality: str
    speaking_style: str
    boundaries: str


def load_companion_persona() -> CompanionPersona:
    """Load the fixed production persona before constructing a turn context."""
    try:
        source = Path(COMPANION_PROFILE_SOURCE)
        if not source.is_absolute():
            source = Path(__file__).parents[2] / source
        profile = json.loads(source.read_text(encoding="utf-8"))
        CharacterManager.validate_profile(profile)
        if (
            profile.get("id") != COMPANION_ID
            or profile.get("name") != COMPANION_DISPLAY_NAME
        ):
            raise ValueError("fixed companion identity mismatch")
        return CompanionPersona(
            id=profile["id"].strip(),
            display_name=profile["name"].strip(),
            profile=profile["profile"].strip(),
            personality=profile["personality"].strip(),
            speaking_style=profile["speaking_style"].strip(),
            boundaries=profile["boundaries"].strip(),
        )
    except Exception:
        raise CompanionConfigurationError(
            "Companion profile configuration is invalid"
        ) from None
