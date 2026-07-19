from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.api.v1.schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from app.auth.dependencies import (
    AuthenticatedAccount,
    get_auth_service,
    require_account,
)
from app.auth.service import AuthenticationError, AuthService, RegistrationError


class AuthValidationRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original_handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            try:
                return await original_handler(request)
            except RequestValidationError:
                if self.path.endswith("/register"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Registration could not be completed.",
                    ) from None
                if self.path.endswith("/login"):
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid email or password.",
                        headers={"WWW-Authenticate": "Bearer"},
                    ) from None
                raise

        return route_handler


router = APIRouter(
    prefix="/auth",
    tags=["product-auth"],
    route_class=AuthValidationRoute,
)


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    request: RegisterRequest,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthResponse:
    if request.adult_confirmed is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration could not be completed.",
        )
    try:
        user, raw_token = service.register(
            email=request.email,
            password=request.password,
            adult_confirmed=request.adult_confirmed is True,
            terms_version=request.terms_version,
            privacy_version=request.privacy_version,
            invite_code=request.invite_code,
        )
    except RegistrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    _prevent_token_caching(response)
    return AuthResponse(access_token=raw_token, user=UserResponse.from_user(user))


@router.post("/login", response_model=AuthResponse)
def login(
    request: LoginRequest,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthResponse:
    try:
        user, raw_token = service.login(request.email, request.password)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    _prevent_token_caching(response)
    return AuthResponse(access_token=raw_token, user=UserResponse.from_user(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    account: Annotated[AuthenticatedAccount, Depends(require_account)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> Response:
    service.logout(account.raw_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _prevent_token_caching(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
