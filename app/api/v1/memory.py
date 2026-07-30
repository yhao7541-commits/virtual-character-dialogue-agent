"""Authenticated memory management routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.v1.dependencies import get_current_user, get_product_character_manager
from app.api.v1.schemas import MemoryTopicUpdate
from app.characters.character_manager import CharacterManager
from app.memory.memory_manager import (
    delete_memory_topic,
    get_memory_topic,
    list_memories,
    update_memory_topic,
)

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("")
def get_memory(
    character_id: str = Query(..., min_length=1),
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    _require_character(manager, user["id"], character_id)
    return list_memories(user["id"], character_id)


@router.delete("/topics/{topic_path:path}")
def delete_topic(
    topic_path: str,
    character_id: str = Query(..., min_length=1),
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    _require_character(manager, user["id"], character_id)
    try:
        return delete_memory_topic(user["id"], character_id, topic_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Memory topic not found") from exc


@router.get("/topics/{topic_path:path}")
def get_topic(
    topic_path: str,
    character_id: str = Query(..., min_length=1),
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    _require_character(manager, user["id"], character_id)
    try:
        return get_memory_topic(user["id"], character_id, topic_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Memory topic not found") from exc


@router.patch("/topics/{topic_path:path}")
def update_topic(
    topic_path: str,
    update: MemoryTopicUpdate,
    character_id: str = Query(..., min_length=1),
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
) -> dict[str, Any]:
    _require_character(manager, user["id"], character_id)
    try:
        return update_memory_topic(
            user["id"],
            character_id,
            topic_path,
            description=update.description,
            content=update.content,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Memory topic not found") from exc


def _require_character(manager: CharacterManager, user_id: str, character_id: str) -> None:
    try:
        manager.get_character_for_user(user_id, character_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
