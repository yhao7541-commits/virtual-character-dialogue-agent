"""Character API endpoints."""

from __future__ import annotations

from typing import Any, Protocol

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.schemas import CharacterSummary

router = APIRouter()


class CharacterProfileManager(Protocol):
    def list_characters(self) -> list[dict[str, Any]]:
        """Return all available character profiles."""

    def get_character(self, character_id: str) -> dict[str, Any]:
        """Return one character profile."""


def get_character_manager(request: Request) -> CharacterProfileManager:
    character_manager = getattr(request.app.state, "character_manager", None)
    if character_manager is None:
        raise RuntimeError("Application character manager is not initialized")
    return character_manager


@router.get(
    "/characters",
    response_model=list[CharacterSummary],
    response_model_exclude_none=True,
)
def list_characters(
    character_manager: CharacterProfileManager = Depends(get_character_manager),
) -> list[dict[str, Any]]:
    return [_to_summary(profile) for profile in character_manager.list_characters()]


@router.get(
    "/characters/{character_id}",
    response_model=CharacterSummary,
    response_model_exclude_none=True,
)
def get_character(
    character_id: str,
    character_manager: CharacterProfileManager = Depends(get_character_manager),
) -> dict[str, Any]:
    try:
        return _to_summary(character_manager.get_character(character_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _to_summary(profile: dict[str, Any]) -> dict[str, Any]:
    return CharacterSummary(
        id=profile["id"],
        name=profile["name"],
        profile=profile["profile"],
        speaking_style=profile["speaking_style"],
        welcome_description=profile.get("welcome_description"),
    ).model_dump()
