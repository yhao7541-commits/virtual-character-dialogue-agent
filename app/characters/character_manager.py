"""Character profile loading and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REQUIRED_PROFILE_FIELDS = {
    "id",
    "name",
    "profile",
    "personality",
    "speaking_style",
    "boundaries",
}
HIGH_RISK_MATERIAL_FIELDS = {
    "official_character_name",
    "official_voice",
    "official_artwork",
    "official_lines",
    "voice_actor",
    "voice_actor_name",
    "voice_actor_timbre",
    "seiyuu",
    "source_ip",
    "ip_owner",
}


class CharacterManager:
    def __init__(self, profile_dir: str | Path | None = None) -> None:
        self.profile_dir = Path(profile_dir) if profile_dir is not None else Path(__file__).parent / "profiles"

    def get_character(self, character_id: str) -> dict[str, Any]:
        character_id = _required_string(character_id, "character_id")
        path = self.profile_dir / f"{character_id}.json"
        if not path.exists():
            raise ValueError(f"Character profile not found: {character_id}")

        profile = self._load_profile(path)
        self.validate_profile(profile)
        if profile["id"] != character_id:
            raise ValueError(
                f"Character profile id mismatch for {character_id}: found {profile['id']}"
            )
        return profile

    def list_characters(self) -> list[dict[str, Any]]:
        profiles = [self._load_profile(path) for path in sorted(self.profile_dir.glob("*.json"))]
        for profile in profiles:
            self.validate_profile(profile)
        return sorted(profiles, key=lambda profile: profile["id"])

    @staticmethod
    def validate_profile(profile: dict[str, Any]) -> None:
        if not isinstance(profile, dict):
            raise ValueError("Character profile must be a JSON object")

        invalid_fields = [
            field_name
            for field_name in sorted(REQUIRED_PROFILE_FIELDS)
            if not isinstance(profile.get(field_name), str) or not profile[field_name].strip()
        ]
        if invalid_fields:
            raise ValueError(f"Character profile missing required fields: {', '.join(invalid_fields)}")

        risky_fields = sorted(
            field_name
            for field_name in _flatten_keys(profile)
            if field_name.lower() in HIGH_RISK_MATERIAL_FIELDS
        )
        if risky_fields:
            raise ValueError(
                f"Character profile contains high-risk material fields: {', '.join(risky_fields)}"
            )

    def _load_profile(self, path: Path) -> dict[str, Any]:
        try:
            profile = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid character profile JSON: {path}") from exc

        if not isinstance(profile, dict):
            raise ValueError(f"Character profile must be a JSON object: {path}")
        return profile


def _required_string(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _flatten_keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        keys = list(value.keys())
        for child in value.values():
            keys.extend(_flatten_keys(child))
        return keys
    if isinstance(value, list):
        keys: list[str] = []
        for child in value:
            keys.extend(_flatten_keys(child))
        return keys
    return []
