from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.v1.schemas import (
    ChatReconciliationFailed,
    ChatReconciliationInProgress,
    ChatReconciliationNotFound,
    ChatReconciliationResponse,
    ChatReconciliationSucceeded,
    CompanionChatRequest,
    CompanionChatResponse,
    MemoryProposalResponse,
    MessageResponse,
)
from app.auth.dependencies import AuthenticatedAccount, require_account
from app.companion.chat_service import (
    ChatRequestConflict,
    ChatRequestFailed,
    ChatRequestInProgress,
    ChatService,
    ConversationNotFound,
    ConversationUnavailable,
    FollowUpNotFound,
    FollowUpUnavailable,
    OnboardingRequired,
)


router = APIRouter(tags=["product-chat"])


def get_chat_service(request: Request) -> ChatService:
    return ChatService(
        request.app.state.session_factory,
        classifier=request.app.state.support_mode_classifier,
        reply_generator=request.app.state.orchestrator,
        extractor=request.app.state.memory_proposal_extractor,
        persona=request.app.state.companion_persona,
        settings=request.app.state.settings,
    )


@router.post("/chat", response_model=CompanionChatResponse)
async def chat(
    payload: CompanionChatRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> CompanionChatResponse:
    try:
        result = await service.chat(
            user_id=account.user.id,
            conversation_id=str(payload.conversation_id),
            request_id=str(payload.request_id),
            message=payload.message,
            support_mode=payload.support_mode,
            follow_up_memory_id=(
                str(payload.follow_up_memory_id)
                if payload.follow_up_memory_id is not None
                else None
            ),
        )
    except Exception as exc:
        raise _http_error(exc) from None
    return _chat_response(result)


@router.post(
    "/chat-requests/{request_id}/reconcile",
    response_model=ChatReconciliationResponse,
)
async def reconcile_chat_request(
    request_id: UUID,
    payload: CompanionChatRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatReconciliationResponse:
    if request_id != payload.request_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="request_id_conflict",
        )
    try:
        reconciliation = await service.reconcile(
            user_id=account.user.id,
            conversation_id=str(payload.conversation_id),
            request_id=str(request_id),
            message=payload.message,
            support_mode=payload.support_mode,
            follow_up_memory_id=(
                str(payload.follow_up_memory_id)
                if payload.follow_up_memory_id is not None
                else None
            ),
        )
    except Exception as exc:
        raise _http_error(exc) from None
    if reconciliation.status == "not_found":
        return ChatReconciliationNotFound()
    if reconciliation.status == "in_progress":
        assert reconciliation.retry_after_seconds is not None
        return ChatReconciliationInProgress(
            retry_after_seconds=reconciliation.retry_after_seconds
        )
    if reconciliation.status == "failed":
        return ChatReconciliationFailed(
            failure_code=reconciliation.failure_code or "request_failed"
        )
    assert reconciliation.result is not None
    return ChatReconciliationSucceeded(
        result=_chat_response(reconciliation.result)
    )


def _chat_response(result) -> CompanionChatResponse:
    return CompanionChatResponse(
        request_id=result.request_id,
        conversation_id=result.conversation_id,
        support_mode=result.support_mode,
        support_mode_source=result.support_mode_source,
        user_message=MessageResponse.from_message(result.user_message),
        assistant_message=MessageResponse.from_message(result.assistant_message),
        memory_proposals=[
            MemoryProposalResponse.from_proposal(item)
            for item in result.memory_proposals
        ],
    )


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ConversationNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, FollowUpNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, OnboardingRequired):
        return HTTPException(status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(
        exc,
        (
            ChatRequestConflict,
            ChatRequestInProgress,
            ConversationUnavailable,
            FollowUpUnavailable,
        ),
    ):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, ChatRequestFailed):
        code = str(exc)
        code_status = (
            status.HTTP_409_CONFLICT
            if code
            in {
                "request_abandoned",
                "request_id_conflict",
                "request_in_progress",
                "conversation_unavailable",
                "follow_up_unavailable",
            }
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return HTTPException(code_status, detail=code)
    raise exc
