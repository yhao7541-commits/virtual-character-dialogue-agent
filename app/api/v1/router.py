"""Consumer API router."""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.account import router as account_router
from app.api.v1.characters import router as characters_router
from app.api.v1.chat import router as chat_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.memory import router as memory_router
from app.api.v1.voice import router as voice_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(account_router)
router.include_router(characters_router)
router.include_router(chat_router)
router.include_router(conversations_router)
router.include_router(memory_router)
router.include_router(voice_router)
