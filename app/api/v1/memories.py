from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.api.v1.schemas import (
    MemoryPageResponse,
    MemoryPatchRequest,
    MemoryProposalPageResponse,
    MemoryProposalPatchRequest,
    MemoryProposalResponse,
    MemoryResponse,
)
from app.auth.dependencies import AuthenticatedAccount, require_account
from app.companion.memory_service import (
    MISSING,
    FollowUpResolved,
    InvalidCursor,
    InvalidFollowUpAt,
    MemoryNotFound,
    MemoryProposalNotFound,
    MemoryService,
    ProposalResolved,
    SensitiveMemoryContent,
)


router = APIRouter(tags=["product-memories"])


def get_memory_service(request: Request) -> MemoryService:
    return MemoryService(request.app.state.session_factory)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (MemoryNotFound, MemoryProposalNotFound)):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail="memory_not_found")
    if isinstance(exc, (ProposalResolved, FollowUpResolved)):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(
        exc, (InvalidCursor, InvalidFollowUpAt, SensitiveMemoryContent, ValueError)
    ):
        detail = str(exc)
        if not detail or isinstance(exc, ValueError):
            detail = "invalid_memory_content"
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)
    raise exc


def _follow_up_value(value: str | None):
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise InvalidFollowUpAt("invalid_follow_up_at") from None


@router.get("/memory-proposals", response_model=MemoryProposalPageResponse)
def list_memory_proposals(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
    proposal_status: Annotated[
        Literal["pending", "approved", "rejected", "edited"],
        Query(alias="status"),
    ] = "pending",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: str | None = None,
) -> MemoryProposalPageResponse:
    try:
        page = service.list_proposals(
            account.user.id,
            status=proposal_status,
            limit=limit,
            before=before,
        )
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryProposalPageResponse(
        items=[MemoryProposalResponse.from_proposal(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/memory-proposals/{proposal_id}/approve",
    response_model=MemoryResponse,
)
def approve_memory_proposal(
    proposal_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    try:
        memory = service.approve(account.user.id, proposal_id)
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryResponse.from_memory(memory)


@router.patch("/memory-proposals/{proposal_id}", response_model=MemoryResponse)
def edit_memory_proposal(
    proposal_id: str,
    patch: MemoryProposalPatchRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    fields = patch.model_fields_set
    if not fields:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid_memory_content",
        )
    try:
        memory = service.edit_and_approve(
            account.user.id,
            proposal_id,
            content=patch.content if "content" in fields else MISSING,
            follow_up_at=(
                _follow_up_value(patch.follow_up_at)
                if "follow_up_at" in fields
                else MISSING
            ),
        )
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryResponse.from_memory(memory)


@router.post(
    "/memory-proposals/{proposal_id}/reject",
    response_model=MemoryProposalResponse,
)
def reject_memory_proposal(
    proposal_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryProposalResponse:
    try:
        proposal = service.reject(account.user.id, proposal_id)
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryProposalResponse.from_proposal(proposal)


@router.get("/memories", response_model=MemoryPageResponse)
def list_memories(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: str | None = None,
) -> MemoryPageResponse:
    try:
        page = service.list_memories(
            account.user.id,
            limit=limit,
            before=before,
        )
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryPageResponse(
        items=[MemoryResponse.from_memory(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.patch("/memories/{memory_id}", response_model=MemoryResponse)
def patch_memory(
    memory_id: str,
    patch: MemoryPatchRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    fields = patch.model_fields_set
    if not fields:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid_memory_content",
        )
    try:
        memory = service.update_memory(
            account.user.id,
            memory_id,
            content=patch.content if "content" in fields else MISSING,
            follow_up_at=(
                _follow_up_value(patch.follow_up_at)
                if "follow_up_at" in fields
                else MISSING
            ),
        )
    except Exception as exc:
        raise _http_error(exc) from None
    return MemoryResponse.from_memory(memory)


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> Response:
    try:
        service.delete_memory(account.user.id, memory_id)
    except Exception as exc:
        raise _http_error(exc) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
