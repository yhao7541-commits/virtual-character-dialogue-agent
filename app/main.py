"""Application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agent.orchestrator import AgentOrchestrator
from app.characters.character_manager import CharacterManager
from app.core.config import Settings, get_settings
from app.core.paths import data_dir
from app.product.store import ProductStore
from app.product.account_lock import account_lock
from app.product.rate_limit import AuthRateLimiter
from app.product.security import TrustedOriginMiddleware
from app.product.background_jobs import BackgroundJobStore, PersistentPostReplyScheduler
from app.product.request_context import RequestContextMiddleware
from app.voice.tts_jobs import TTSJobManager


@asynccontextmanager
async def app_lifespan(app: FastAPI):
    app.state.tts_job_manager.remove_orphaned_audio(data_dir() / "audio_outputs")
    app.state.product_store.delete_expired_sessions()
    worker = getattr(app.state, "background_worker", None)
    if worker is not None:
        worker.start()
    try:
        yield
    finally:
        app.state.tts_job_manager.shutdown()
        if worker is not None:
            worker.stop()


def register_middleware(app: FastAPI) -> None:
    """Register middleware once the real FastAPI app is available."""
    app.add_middleware(TrustedOriginMiddleware, settings=app.state.settings)
    app.add_middleware(RequestContextMiddleware)


def register_app_state(
    app: FastAPI,
    *,
    orchestrator: Any | None = None,
    character_manager: Any | None = None,
    asr_client: Any | None = None,
    tts_client: Any | None = None,
    voice_clone_client: Any | None = None,
    settings: Settings | None = None,
    product_store: ProductStore | None = None,
) -> None:
    resolved_settings = settings or get_settings()
    resolved_product_store = product_store or ProductStore.from_database_url(
        resolved_settings.database_url
    )
    resolved_character_manager = (
        character_manager
        if character_manager is not None
        else CharacterManager(
            private_store=resolved_product_store,
            allowed_character_id=resolved_settings.single_character_id,
        )
    )
    app.state.settings = resolved_settings
    app.state.product_store = resolved_product_store
    app.state.auth_rate_limiter = AuthRateLimiter(
        limit=resolved_settings.auth_attempt_limit,
        window_seconds=resolved_settings.auth_attempt_window_seconds,
    )
    app.state.character_manager = resolved_character_manager
    app.state.background_worker = None
    if orchestrator is not None:
        app.state.orchestrator = orchestrator
    elif resolved_settings.background_jobs_enabled:
        job_store = BackgroundJobStore(resolved_product_store.database_path)
        worker = PersistentPostReplyScheduler(
            job_store,
            max_attempts=resolved_settings.background_job_max_attempts,
            poll_interval_ms=resolved_settings.background_job_poll_interval_ms,
            retention_hours=resolved_settings.background_job_retention_hours,
        )
        resolved_orchestrator = AgentOrchestrator(
            settings=resolved_settings,
            character_manager=resolved_character_manager,
            background_scheduler=worker,
        )
        def run_post_reply_for_active_user(payload: dict[str, Any]) -> None:
            context = payload.get("context")
            user_id = context.get("user_id") if isinstance(context, dict) else None
            if not isinstance(user_id, str):
                raise ValueError("Post-reply job is missing user_id")
            with account_lock(user_id):
                if resolved_product_store.user_exists(user_id):
                    resolved_orchestrator.run_post_reply_job(payload)

        worker.set_handler(run_post_reply_for_active_user)
        app.state.orchestrator = resolved_orchestrator
        app.state.background_worker = worker
    else:
        app.state.orchestrator = AgentOrchestrator(
            settings=resolved_settings,
            character_manager=resolved_character_manager,
        )
    app.state.asr_client = asr_client
    app.state.tts_client = tts_client
    app.state.voice_clone_client = voice_clone_client
    app.state.tts_job_manager = TTSJobManager()


def register_routers(app: FastAPI) -> None:
    from app.api.health import router as health_router
    from app.api.v1.router import router as consumer_router

    app.include_router(health_router)
    app.include_router(consumer_router, prefix="/api/v1")
    if app.state.settings.legacy_api_enabled:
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


def register_static_app(app: FastAPI) -> None:
    dist_dir = Path(app.state.settings.web_dist_dir)
    if not dist_dir.is_absolute():
        dist_dir = Path.cwd() / dist_dir
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=dist_dir, html=True), name="web")


def create_app(
    *,
    orchestrator: Any | None = None,
    character_manager: Any | None = None,
    asr_client: Any | None = None,
    tts_client: Any | None = None,
    voice_clone_client: Any | None = None,
    settings: Settings | None = None,
    product_store: ProductStore | None = None,
) -> FastAPI:
    app = FastAPI(title="Local Character Voice Agent", lifespan=app_lifespan)
    register_app_state(
        app,
        orchestrator=orchestrator,
        character_manager=character_manager,
        asr_client=asr_client,
        tts_client=tts_client,
        voice_clone_client=voice_clone_client,
        settings=settings,
        product_store=product_store,
    )
    register_middleware(app)
    register_routers(app)
    register_static_app(app)
    return app


app = create_app()
