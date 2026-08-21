"""Email/password authentication routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.v1.dependencies import (
    get_auth_rate_limiter,
    get_current_user,
    get_product_settings,
    get_product_store,
)
from app.api.v1.schemas import AuthCredentials, UserPublic
from app.core.config import Settings
from app.product.store import ProductStore
from app.product.rate_limit import AuthRateLimiter

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(
    credentials: AuthCredentials,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_product_settings),
    store: ProductStore = Depends(get_product_store),
    limiter: AuthRateLimiter = Depends(get_auth_rate_limiter),
) -> dict[str, Any]:
    if not settings.registration_enabled:
        raise HTTPException(status_code=403, detail="Registration is disabled")
    rate_limit_key = _rate_limit_key(request, credentials.email)
    _enforce_rate_limit(limiter, rate_limit_key)
    try:
        user = store.create_user(credentials.email, credentials.password)
    except ValueError as exc:
        limiter.record_failure(rate_limit_key)
        message = str(exc)
        status_code = 409 if "already registered" in message else 400
        raise HTTPException(status_code=status_code, detail=message) from exc
    token = store.create_session(user["id"], ttl_hours=settings.session_ttl_hours)
    limiter.reset(rate_limit_key)
    _set_session_cookie(response, token, settings)
    return user


@router.post("/login", response_model=UserPublic)
def login(
    credentials: AuthCredentials,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_product_settings),
    store: ProductStore = Depends(get_product_store),
    limiter: AuthRateLimiter = Depends(get_auth_rate_limiter),
) -> dict[str, Any]:
    rate_limit_key = _rate_limit_key(request, credentials.email)
    _enforce_rate_limit(limiter, rate_limit_key)
    try:
        user = store.authenticate_user(credentials.email, credentials.password)
    except ValueError:
        user = None
    if user is None:
        limiter.record_failure(rate_limit_key)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = store.create_session(user["id"], ttl_hours=settings.session_ttl_hours)
    limiter.reset(rate_limit_key)
    _set_session_cookie(response, token, settings)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_product_settings),
    store: ProductStore = Depends(get_product_store),
) -> Response:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        store.revoke_session(token)
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=_secure_cookie(settings),
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserPublic)
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return user


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 60 * 60,
        path="/",
        httponly=True,
        secure=_secure_cookie(settings),
        samesite="lax",
    )


def _secure_cookie(settings: Settings) -> bool:
    return settings.app_env.strip().lower() not in {"local", "dev", "test"}


def _rate_limit_key(request: Request, email: str) -> str:
    client_host = request.client.host if request.client is not None else "unknown"
    return f"{client_host}:{email.strip().casefold()}"


def _enforce_rate_limit(limiter: AuthRateLimiter, key: str) -> None:
    retry_after = limiter.retry_after(key)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )
