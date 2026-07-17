"""Memory API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.memory.memory_manager import delete_memory_topic, list_memories

router = APIRouter()


@router.get("/memory")
def get_memory(
    user_id: str = Query(..., min_length=1),
    character_id: str = Query(..., min_length=1),
) -> dict:
    return list_memories(user_id, character_id)


@router.delete("/memory/topics/{topic_path:path}")
def delete_topic(
    topic_path: str,
    user_id: str = Query(..., min_length=1),
    character_id: str = Query(..., min_length=1),
) -> dict:
    try:
        return delete_memory_topic(user_id, character_id, topic_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

