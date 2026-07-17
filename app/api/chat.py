"""Chat API endpoints."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.schemas import ChatRequest, ChatResponse

router = APIRouter()


class ChatOrchestrator(Protocol):
    async def chat(
        self,
        *,
        user_id: str,
        character_id: str,
        conversation_id: str,
        message: str,
    ) -> dict[str, Any]:
        """Run one chat turn."""


def get_orchestrator(request: Request) -> ChatOrchestrator:
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:
        raise RuntimeError("Application orchestrator is not initialized")
    return orchestrator


def resolve_conversation_id(req: ChatRequest) -> str:
    return req.conversation_id or f"conversation_{uuid4().hex}"


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    orchestrator: ChatOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    try:
        return await orchestrator.chat(
            user_id=req.user_id,
            character_id=req.character_id,
            conversation_id=resolve_conversation_id(req),
            message=req.message,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Chat request failed") from exc
