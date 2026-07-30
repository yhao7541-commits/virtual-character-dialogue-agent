"""Authenticated conversation history routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.agent.conversation_store import (
    delete_conversation,
    list_conversations,
    load_conversation,
)
from app.api.v1.dependencies import get_current_user
from app.api.v1.schemas import ConversationDetail, ConversationSummary

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
def get_conversations(
    character_id: str | None = Query(default=None, min_length=1),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return [
        _conversation_summary(item)
        for item in list_conversations(user["id"], character_id=character_id)
    ]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    payload = load_conversation(conversation_id)
    if payload is None or payload.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {
        **_conversation_summary(payload),
        "user_id": payload["user_id"],
        "messages": [_public_message(item) for item in payload.get("messages", [])],
    }

@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_conversation(
    conversation_id: str,
    user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    if not delete_conversation(conversation_id, user["id"]):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _conversation_summary(payload: dict[str, Any]) -> dict[str, Any]:
    messages = payload.get("messages", [])
    created_at = str(payload.get("created_at") or "")
    updated_at = str(payload.get("updated_at") or created_at)
    return {
        "id": payload["conversation_id"],
        "character_id": payload["character_id"],
        "title": _conversation_title(messages),
        "created_at": created_at,
        "updated_at": updated_at,
        "message_count": len(messages) if isinstance(messages, list) else 0,
    }


def _conversation_title(messages: Any) -> str:
    if isinstance(messages, list):
        for item in messages:
            if (
                isinstance(item, dict)
                and item.get("role") == "user"
                and isinstance(item.get("content"), str)
            ):
                content = item["content"].strip()
                return content[:32] if content else "新对话"
    return "新对话"


def _public_message(item: Any) -> dict[str, str]:
    if not isinstance(item, dict):
        raise ValueError("Invalid conversation message")
    return {
        "id": str(item.get("id") or ""),
        "role": str(item.get("role") or ""),
        "content": str(item.get("content") or ""),
        "created_at": str(item.get("created_at") or ""),
    }
