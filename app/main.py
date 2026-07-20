"""Application entrypoint."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.agent.orchestrator import AgentOrchestrator
from app.characters.character_manager import CharacterManager
from app.companion.constants import load_companion_persona
from app.companion.memory_service import LLMMemoryProposalExtractor
from app.companion.modes import LLMSupportModeClassifier
from app.core.config import Settings, get_settings, validate_settings
from app.db.session import create_session_factory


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
    classifier: Any | None = None,
    extractor: Any | None = None,
    persona: Any | None = None,
    settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    resolved_orchestrator = (
        orchestrator if orchestrator is not None else AgentOrchestrator(settings=settings)
    )
    memory_llm_client = getattr(resolved_orchestrator, "memory_llm_client", None)
    app.state.orchestrator = resolved_orchestrator
    app.state.character_manager = (
        character_manager if character_manager is not None else CharacterManager()
    )
    app.state.asr_client = asr_client
    app.state.tts_client = tts_client
    app.state.voice_clone_client = voice_clone_client
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.support_mode_classifier = (
        classifier
        if classifier is not None
        else LLMSupportModeClassifier(memory_llm_client)
    )
    app.state.memory_proposal_extractor = (
        extractor
        if extractor is not None
        else LLMMemoryProposalExtractor(
            memory_llm_client,
            product_timezone=settings.product_timezone,
        )
    )
    app.state.companion_persona = (
        persona if persona is not None else load_companion_persona()
    )


def register_routers(app: FastAPI, *, settings: Settings) -> None:
    from app.api.health import router as health_router
    from app.api.v1.router import router as v1_router

    app.include_router(health_router)
    app.include_router(v1_router)
    if not settings.developer_routes_enabled:
        return

    from app.api.characters import router as characters_router
    from app.api.chat import router as chat_router
    from app.api.harness import router as harness_router
    from app.api.memory import router as memory_router
    from app.api.voice import router as voice_router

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
    classifier: Any | None = None,
    extractor: Any | None = None,
    persona: Any | None = None,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> FastAPI:
    if settings is None:
        resolved_settings = get_settings()
    else:
        validate_settings(settings)
        resolved_settings = settings
    resolved_session_factory = session_factory or create_session_factory(
        resolved_settings.database_url
    )
    app = FastAPI(title="Local Character Voice Agent")
    register_app_state(
        app,
        orchestrator=orchestrator,
        character_manager=character_manager,
        asr_client=asr_client,
        tts_client=tts_client,
        voice_clone_client=voice_clone_client,
        classifier=classifier,
        extractor=extractor,
        persona=persona,
        settings=resolved_settings,
        session_factory=resolved_session_factory,
    )
    register_middleware(app)
    register_routers(app, settings=resolved_settings)
    return app


app = create_app()
