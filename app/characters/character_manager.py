"""Character profile loading and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol


class PrivateCharacterStore(Protocol):
    def list_private_characters(self, owner_id: str) -> list[dict[str, Any]]:
        """Return private characters owned by one user."""

    def get_private_character(
        self,
        owner_id: str,
        character_id: str,
    ) -> dict[str, Any] | None:
        """Return one private character if it belongs to the user."""

    def create_private_character(
        self,
        owner_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a private character."""

    def update_private_character(
        self,
        owner_id: str,
        character_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Update a private character."""

    def delete_private_character(self, owner_id: str, character_id: str) -> bool:
        """Delete a private character."""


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
    def __init__(
        self,
        profile_dir: str | Path | None = None,
        *,
        private_store: PrivateCharacterStore | None = None,
        allowed_character_id: str | None = None,
    ) -> None:
        self.profile_dir = Path(profile_dir) if profile_dir is not None else Path(__file__).parent / "profiles"
        self.private_store = private_store
        normalized_character_id = (allowed_character_id or "").strip()
        self.allowed_character_id = normalized_character_id or None

    def get_character(self, character_id: str) -> dict[str, Any]:
        character_id = _required_string(character_id, "character_id")
        self._ensure_character_allowed(character_id)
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
        paths = sorted(self.profile_dir.glob("*.json"))
        if self.allowed_character_id is not None:
            paths = [path for path in paths if path.stem == self.allowed_character_id]
        profiles = [self._load_profile(path) for path in paths]
        for profile in profiles:
            self.validate_profile(profile)
        return sorted(profiles, key=lambda profile: profile["id"])

    def list_characters_for_user(self, user_id: str) -> list[dict[str, Any]]:
        built_in = [
            {**profile, "is_builtin": True, "is_editable": False}
            for profile in self.list_characters()
        ]
        if self.private_store is None:
            return built_in
        if self.allowed_character_id is not None:
            return built_in
        private = self.private_store.list_private_characters(user_id)
        for profile in private:
            self.validate_profile(profile)
        return [*built_in, *private]

    def get_character_for_user(self, user_id: str, character_id: str) -> dict[str, Any]:
        character_id = _required_string(character_id, "character_id")
        self._ensure_character_allowed(character_id)
        try:
            return {
                **self.get_character(character_id),
                "is_builtin": True,
                "is_editable": False,
            }
        except ValueError:
            pass
        if self.private_store is None:
            raise ValueError(f"Character profile not found: {character_id}")
        profile = self.private_store.get_private_character(user_id, character_id)
        if profile is None:
            raise ValueError(f"Character profile not found: {character_id}")
        self.validate_profile(profile)
        return profile

    def create_character_for_user(
        self,
        user_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        if self.allowed_character_id is not None:
            raise PermissionError("Character creation is disabled in single-character mode")
        if self.private_store is None:
            raise RuntimeError("Private character storage is not configured")
        profile = self.private_store.create_private_character(user_id, fields)
        self.validate_profile(profile)
        return profile

    def update_character_for_user(
        self,
        user_id: str,
        character_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any] | None:
        if (
            self.allowed_character_id is not None
            and character_id != self.allowed_character_id
        ):
            return None
        if (self.profile_dir / f"{character_id}.json").exists():
            raise PermissionError("Built-in characters are read-only")
        if self.private_store is None:
            return None
        profile = self.private_store.update_private_character(user_id, character_id, fields)
        if profile is not None:
            self.validate_profile(profile)
        return profile

    def delete_character_for_user(self, user_id: str, character_id: str) -> bool:
        if (
            self.allowed_character_id is not None
            and character_id != self.allowed_character_id
        ):
            return False
        if (self.profile_dir / f"{character_id}.json").exists():
            raise PermissionError("Built-in characters are read-only")
        if self.private_store is None:
            return False
        return self.private_store.delete_private_character(user_id, character_id)

    def _ensure_character_allowed(self, character_id: str) -> None:
        if (
            self.allowed_character_id is not None
            and character_id != self.allowed_character_id
        ):
            raise ValueError(f"Character profile not found: {character_id}")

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
