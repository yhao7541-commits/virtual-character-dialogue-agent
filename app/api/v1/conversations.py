from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.v1.schemas import (
    ConversationResponse,
    CreateConversationRequest,
    MessagePageResponse,
    MessageResponse,
)
from app.auth.dependencies import AuthenticatedAccount, require_account
from app.companion.constants import COMPANION_ID
from app.conversations.service import (
    ConversationNotFound,
    ConversationService,
    ConversationUnavailable,
    InvalidCursor,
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
    if normalized != COMPANION_ID:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid_companion_id",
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
    if request.companion_id != COMPANION_ID:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid_companion_id",
        )
    try:
        conversation = service.create(account.user.id, request.companion_id)
    except ConversationUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from None
    return ConversationResponse.from_conversation(conversation)


@router.get("/{conversation_id}/messages", response_model=MessagePageResponse)
def list_messages(
    conversation_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: Annotated[str | None, Query()] = None,
) -> MessagePageResponse:
    try:
        page = service.list_messages(
            account.user.id,
            conversation_id,
            companion_id=COMPANION_ID,
            limit=limit,
            before=before,
        )
    except ConversationNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from None
    except InvalidCursor:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid_cursor",
        ) from None
    return MessagePageResponse(
        items=[MessageResponse.from_message(message) for message in page.items],
        next_cursor=page.next_cursor,
    )
