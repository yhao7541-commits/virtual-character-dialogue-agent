"""Authenticated built-in and private character routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.v1.dependencies import get_current_user, get_product_character_manager
from app.api.v1.schemas import CharacterCreate, CharacterPublic, CharacterUpdate
from app.agent.conversation_store import delete_character_conversations
from app.characters.character_manager import CharacterManager
from app.memory.memory_manager import delete_character_memory

router = APIRouter(prefix="/characters", tags=["characters"])


@router.get("", response_model=list[CharacterPublic])
def list_characters(
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> list[dict[str, Any]]:
    return [
        _public_character(profile)
        for profile in manager.list_characters_for_user(user["id"])
    ]


@router.post("", response_model=CharacterPublic, status_code=status.HTTP_201_CREATED)
def create_character(
    character: CharacterCreate,
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    try:
        return _public_character(
            manager.create_character_for_user(
                user["id"],
                character.model_dump(),
            )
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{character_id}", response_model=CharacterPublic)
def get_character(
    character_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    try:
        return _public_character(
            manager.get_character_for_user(user["id"], character_id)
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc


@router.patch("/{character_id}", response_model=CharacterPublic)
def update_character(
    character_id: str,
    update: CharacterUpdate,
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    try:
        result = manager.update_character_for_user(
            user["id"],
            character_id,
            update.model_dump(exclude_unset=True),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Character not found")
    return _public_character(result)


@router.delete("/{character_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_character(
    character_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> Response:
    try:
        deleted = manager.delete_character_for_user(user["id"], character_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Character not found")
    delete_character_conversations(user["id"], character_id)
    delete_character_memory(user["id"], character_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _public_character(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": profile["id"],
        "name": profile["name"],
        "profile": profile["profile"],
        "personality": profile["personality"],
        "speaking_style": profile["speaking_style"],
        "boundaries": profile["boundaries"],
        "welcome_description": profile.get("welcome_description"),
        "is_builtin": bool(profile.get("is_builtin")),
        "is_editable": bool(profile.get("is_editable")),
    }
