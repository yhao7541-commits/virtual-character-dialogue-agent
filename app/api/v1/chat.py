"""Authenticated chat route with server-owned identity and conversation IDs."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.agent.conversation_store import load_conversation
from app.api.v1.dependencies import (
    get_current_user,
    get_product_character_manager,
    get_product_orchestrator,
)
from app.api.v1.schemas import ConsumerChatRequest, ConsumerChatResponse
from app.characters.character_manager import CharacterManager

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ConsumerChatResponse)
async def chat(
    request: ConsumerChatRequest,
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
    orchestrator: Any = Depends(get_product_orchestrator),
) -> dict[str, Any]:
    try:
        manager.get_character_for_user(user["id"], request.character_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    conversation_id = request.conversation_id
    if conversation_id:
        existing = load_conversation(conversation_id)
        if (
            existing is None
            or existing.get("user_id") != user["id"]
            or existing.get("character_id") != request.character_id
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation_id = f"conversation_{uuid4().hex}"

    try:
        result = await orchestrator.chat(
            user_id=user["id"],
            character_id=request.character_id,
            conversation_id=conversation_id,
            message=request.message,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Chat request failed") from exc
    return {"conversation_id": conversation_id, **result}
