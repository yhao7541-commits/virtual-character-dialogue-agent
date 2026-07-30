"""Shared dependencies for authenticated consumer routes."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.characters.character_manager import CharacterManager
from app.core.config import Settings
from app.product.store import ProductStore
from app.product.rate_limit import AuthRateLimiter


def get_product_store(request: Request) -> ProductStore:
    store = getattr(request.app.state, "product_store", None)
    if store is None:
        raise RuntimeError("Product store is not initialized")
    return store


def get_auth_rate_limiter(request: Request) -> AuthRateLimiter:
    limiter = getattr(request.app.state, "auth_rate_limiter", None)
    if limiter is None:
        raise RuntimeError("Authentication rate limiter is not initialized")
    return limiter


def get_product_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise RuntimeError("Application settings are not initialized")
    return settings


def get_product_character_manager(request: Request) -> CharacterManager:
    manager = getattr(request.app.state, "character_manager", None)
    if manager is None:
        raise RuntimeError("Character manager is not initialized")
    return manager


def get_product_orchestrator(request: Request) -> Any:
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:
        raise RuntimeError("Application orchestrator is not initialized")
    return orchestrator


def get_current_user(request: Request) -> dict[str, Any]:
    settings = get_product_settings(request)
    token = request.cookies.get(settings.session_cookie_name)
    user = get_product_store(request).get_user_by_session(token or "")
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user
