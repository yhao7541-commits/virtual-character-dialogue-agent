from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.v1.schemas import (
    ConversationResponse,
    CreateConversationRequest,
    MessageResponse,
)
from app.auth.dependencies import AuthenticatedAccount, require_account
from app.conversations.service import (
    ConversationNotFound,
    ConversationService,
    ConversationUnavailable,
)


router = APIRouter(prefix="/conversations", tags=["product-conversations"])


def get_conversation_service(request: Request) -> ConversationService:
    return ConversationService(request.app.state.session_factory)


def valid_companion_id(
    companion_id: Annotated[str, Query(min_length=1, max_length=128)],
) -> str:
    normalized = companion_id.strip()
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid companion_id.",
        )
    return normalized


@router.get("/current", response_model=ConversationResponse)
def get_current_conversation(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    companion_id: Annotated[str, Depends(valid_companion_id)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    conversation = service.get_current(account.user.id, companion_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return ConversationResponse.from_conversation(conversation)


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    request: CreateConversationRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    try:
        conversation = service.create(account.user.id, request.companion_id)
    except ConversationUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return ConversationResponse.from_conversation(conversation)


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def list_messages(
    conversation_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> list[MessageResponse]:
    try:
        messages = service.list_messages(account.user.id, conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from None
    return [MessageResponse.from_message(message) for message in messages]
