from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.v1.schemas import MemoryPageResponse, MemoryResponse
from app.auth.dependencies import AuthenticatedAccount, require_account
from app.companion.follow_up_service import (
    FollowUpNotFound,
    FollowUpResolved,
    FollowUpService,
    FollowUpUnavailable,
)


router = APIRouter(prefix="/follow-ups", tags=["product-follow-ups"])


def get_follow_up_service(request: Request) -> FollowUpService:
    return FollowUpService(request.app.state.session_factory)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FollowUpNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail="memory_not_found")
    if isinstance(exc, (FollowUpResolved, FollowUpUnavailable)):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    raise exc


@router.get("/due", response_model=MemoryPageResponse)
def list_due_follow_ups(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[FollowUpService, Depends(get_follow_up_service)],
    limit: Annotated[int, Query(ge=1, le=10)] = 1,
) -> MemoryPageResponse:
    page = service.due(account.user.id, limit=limit)
    return MemoryPageResponse(
        items=[MemoryResponse.from_memory(item) for item in page.items],
        next_cursor=None,
    )


@router.post("/{memory_id}/show", response_model=MemoryResponse)
def show_follow_up(
    memory_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[FollowUpService, Depends(get_follow_up_service)],
) -> MemoryResponse:
    try:
        memory = service.show(account.user.id, memory_id)
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryResponse.from_memory(memory)

@router.post("/{memory_id}/dismiss", response_model=MemoryResponse)
def dismiss_follow_up(
    memory_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[FollowUpService, Depends(get_follow_up_service)],
) -> MemoryResponse:
    try:
        memory = service.dismiss(account.user.id, memory_id)
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryResponse.from_memory(memory)
