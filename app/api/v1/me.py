from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status

from app.api.v1.schemas import (
    CompanionProfileRequest,
    DeleteAccountRequest,
    OnboardingRequest,
    PreferenceRequest,
    UserResponse,
)
from app.auth.dependencies import (
    AuthenticatedAccount,
    get_auth_service,
    require_account,
    require_user,
)
from app.auth.service import (
    AccountDeletionError,
    AuthenticationError,
    AuthError,
    AuthService,
)
from app.db.models import User


router = APIRouter(tags=["product-account"])


@router.get("/me", response_model=UserResponse)
def get_me(user: Annotated[User, Depends(require_user)]) -> UserResponse:
    return UserResponse.from_user(user)


@router.patch("/me/companion-profile", response_model=UserResponse)
def update_companion_profile(
    request: CompanionProfileRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    try:
        user = service.update_companion_name(
            account.raw_token,
            request.companion_name,
        )
    except AuthenticationError:
        raise _authentication_error() from None
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return UserResponse.from_user(user)


@router.post("/onboarding", response_model=UserResponse)
def complete_onboarding(
    request: OnboardingRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    if request.ai_disclosure_acknowledged is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Onboarding could not be completed.",
        )
    try:
        user = service.complete_onboarding(
            account.raw_token,
            request.support_preference,
            request.companion_name,
            ai_disclosure_acknowledged=True,
        )
    except AuthenticationError:
        raise _authentication_error() from None
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return UserResponse.from_user(user)


@router.patch("/me/preferences", response_model=UserResponse)
def update_preferences(
    request: PreferenceRequest,
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    try:
        user = service.update_support_preference(
            account.raw_token,
            request.support_preference,
        )
    except AuthenticationError:
        raise _authentication_error() from None
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return UserResponse.from_user(user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[AuthService, Depends(get_auth_service)],
    request: Annotated[DeleteAccountRequest | None, Body()] = None,
) -> Response:
    current_password = request.current_password if request is not None else None
    if not current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account deletion could not be completed.",
        )
    try:
        service.delete_account(account.raw_token, current_password)
    except AuthenticationError:
        raise _authentication_error() from None
    except AccountDeletionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _authentication_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
