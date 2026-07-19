"""Fixed production companion configuration."""

from __future__ import annotations

from typing import Any

from app.characters.character_manager import CharacterManager

COMPANION_ID = "character_001"
COMPANION_DISPLAY_NAME = "云翎"
COMPANION_PROFILE_SOURCE = "app/characters/profiles/character_001.json"


class CompanionConfigurationError(ValueError):
    """Raised when the fixed companion profile cannot be used."""


def load_companion_profile(
    character_manager: CharacterManager | None = None,
) -> dict[str, Any]:
    """Load and verify the fixed production companion profile."""
    try:
        profile = (character_manager or CharacterManager()).get_character(COMPANION_ID)
        CharacterManager.validate_profile(profile)
        if (
            profile.get("id") != COMPANION_ID
            or profile.get("name") != COMPANION_DISPLAY_NAME
        ):
            raise ValueError("fixed companion identity mismatch")
        return profile
    except Exception:
        raise CompanionConfigurationError(
            "Companion profile configuration is invalid"
        ) from None
