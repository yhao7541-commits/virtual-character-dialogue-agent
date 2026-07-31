"""Authenticated account security and data-rights routes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.agent.conversation_store import delete_user_conversations, list_conversations
from app.api.v1.auth import _secure_cookie, _set_session_cookie
from app.api.v1.dependencies import (
    get_current_user,
    get_product_settings,
    get_product_store,
)
from app.api.v1.schemas import AccountDelete, PasswordChange
from app.core.config import Settings
from app.memory.file_store import user_memory_root
from app.memory.memory_manager import delete_user_memory, list_memories
from app.product.account_lock import account_lock
from app.product.store import ProductStore
from app.voice.voice_clone import VoiceCloneClient

router = APIRouter(prefix="/account", tags=["account"])


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    change: PasswordChange,
    response: Response,
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_product_settings),
    store: ProductStore = Depends(get_product_store),
) -> Response:
    if not store.change_password(
        user["id"],
        change.current_password,
        change.new_password,
    ):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    token = store.create_session(user["id"], ttl_hours=settings.session_ttl_hours)
    _set_session_cookie(response, token, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/export")
def export_account_data(
    user: dict[str, Any] = Depends(get_current_user),
    store: ProductStore = Depends(get_product_store),
) -> JSONResponse:
    memory: dict[str, Any] = {}
    root = user_memory_root(user["id"])
    if root.is_dir():
        for character_root in sorted(path for path in root.iterdir() if path.is_dir()):
            memory[character_root.name] = list_memories(user["id"], character_root.name)
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": user,
        "private_characters": store.list_private_characters(user["id"]),
        "conversations": list_conversations(user["id"]),
        "memory": memory,
    }
    return JSONResponse(
        payload,
        headers={
            "Content-Disposition": 'attachment; filename="character-echo-data.json"',
        },
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    deletion: AccountDelete,
    request: Request,
    response: Response,
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_product_settings),
    store: ProductStore = Depends(get_product_store),
) -> Response:
    user_id = user["id"]
    with account_lock(user_id):
        if not store.verify_user_password(user_id, deletion.password):
            raise HTTPException(status_code=401, detail="Password is incorrect")
        worker = getattr(request.app.state, "background_worker", None)
        if worker is not None:
            worker.store.delete_for_user(user_id)
        request.app.state.tts_job_manager.delete_for_user(user_id)
        voice_clone_client = getattr(request.app.state, "voice_clone_client", None)
        if voice_clone_client is None:
            voice_clone_client = VoiceCloneClient(settings=settings)
        voice_clone_client.delete_voices_for_user(user_id)
        delete_user_conversations(user_id)
        delete_user_memory(user_id)
        if not store.delete_user(user_id):
            raise HTTPException(status_code=404, detail="Account not found")
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=_secure_cookie(settings),
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
