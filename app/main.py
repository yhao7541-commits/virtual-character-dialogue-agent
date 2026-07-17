"""Application entrypoint."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from app.agent.orchestrator import AgentOrchestrator
from app.characters.character_manager import CharacterManager
from app.core.config import Settings


def register_middleware(app: FastAPI) -> None:
    """Register middleware once the real FastAPI app is available."""


def register_app_state(
    app: FastAPI,
    *,
    orchestrator: Any | None = None,
    character_manager: Any | None = None,
    asr_client: Any | None = None,
    tts_client: Any | None = None,
    voice_clone_client: Any | None = None,
    settings: Settings | None = None,
) -> None:
    app.state.orchestrator = (
        orchestrator if orchestrator is not None else AgentOrchestrator(settings=settings)
    )
    app.state.character_manager = (
        character_manager if character_manager is not None else CharacterManager()
    )
    app.state.asr_client = asr_client
    app.state.tts_client = tts_client
    app.state.voice_clone_client = voice_clone_client


def register_routers(app: FastAPI) -> None:
    from app.api.characters import router as characters_router
    from app.api.chat import router as chat_router
    from app.api.harness import router as harness_router
    from app.api.health import router as health_router
    from app.api.memory import router as memory_router
    from app.api.voice import router as voice_router

    app.include_router(health_router)
    app.include_router(chat_router, prefix="/api")
    app.include_router(characters_router, prefix="/api")
    app.include_router(memory_router, prefix="/api")
    app.include_router(harness_router, prefix="/api")
    app.include_router(voice_router, prefix="/api")


def create_app(
    *,
    orchestrator: Any | None = None,
    character_manager: Any | None = None,
    asr_client: Any | None = None,
    tts_client: Any | None = None,
    voice_clone_client: Any | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    app = FastAPI(title="Local Character Voice Agent")
    register_app_state(
        app,
        orchestrator=orchestrator,
        character_manager=character_manager,
        asr_client=asr_client,
        tts_client=tts_client,
        voice_clone_client=voice_clone_client,
        settings=settings,
    )
    register_middleware(app)
    register_routers(app)
    return app


app = create_app()
