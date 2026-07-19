from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.service import AuthService
from app.db.models import User


_bearer = HTTPBearer(auto_error=False)
_AUTHENTICATION_REQUIRED = "Authentication required."


@dataclass(frozen=True)
class AuthenticatedAccount:
    user: User
    raw_token: str


def get_auth_service(request: Request) -> AuthService:
    return AuthService(request.app.state.session_factory, request.app.state.settings)


def require_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthenticatedAccount:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise _authentication_error()

    user = service.authenticate(credentials.credentials)
    if user is None:
        raise _authentication_error()
    return AuthenticatedAccount(user=user, raw_token=credentials.credentials)


def require_user(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
) -> User:
    return account.user


def _authentication_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=_AUTHENTICATION_REQUIRED,
        headers={"WWW-Authenticate": "Bearer"},
    )
