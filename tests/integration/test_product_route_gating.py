from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import create_session_factory
from app.main import create_app


def build_app(settings: Settings) -> FastAPI:
    return create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=settings,
        session_factory=create_session_factory("sqlite:///:memory:"),
    )


def test_local_app_keeps_legacy_routes() -> None:
    client = TestClient(build_app(Settings()))

    response = client.post("/api/chat", json={})

    assert response.status_code == 422


def test_production_app_hides_all_legacy_developer_routes() -> None:
    client = TestClient(
        build_app(
            Settings(
                app_env="production",
                developer_routes_enabled=False,
            )
        )
    )
    legacy_requests = [
        ("POST", "/api/chat"),
        ("GET", "/api/characters"),
        ("GET", "/api/characters/character_001"),
        ("GET", "/api/memory"),
        ("DELETE", "/api/memory/topics/topic"),
        ("POST", "/api/harness/run"),
        ("POST", "/api/voice-chat"),
        ("POST", "/api/voice-tts"),
        ("POST", "/api/voices"),
        ("GET", "/api/voices"),
        ("DELETE", "/api/voices/voice_001"),
        ("GET", "/api/voice-audio/reply.wav"),
    ]

    for method, path in legacy_requests:
        response = client.request(method, path)
        assert response.status_code == 404, f"{method} {path} remained exposed"

    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/me").status_code == 401


def test_explicit_unsafe_production_override_keeps_legacy_routes() -> None:
    client = TestClient(
        build_app(
            Settings(
                app_env="production",
                developer_routes_enabled=True,
                allow_unsafe_developer_routes=True,
            )
        )
    )

    response = client.post("/api/chat", json={})

    assert response.status_code == 422


def test_create_app_rejects_unsafe_explicit_production_settings() -> None:
    with pytest.raises(ValueError, match="developer routes must be disabled in production"):
        build_app(
            Settings(
                app_env="production",
                developer_routes_enabled=True,
                allow_unsafe_developer_routes=False,
            )
        )


def test_production_openapi_only_exposes_product_and_health_routes() -> None:
    app = build_app(
        Settings(
            app_env="production",
            developer_routes_enabled=False,
        )
    )

    paths = set(app.openapi()["paths"])

    assert "/health" in paths
    assert "/api/v1/me" in paths
    assert not {
        "/api/chat",
        "/api/characters",
        "/api/characters/{character_id}",
        "/api/memory",
        "/api/memory/topics/{topic_path}",
        "/api/harness/run",
        "/api/voice-chat",
        "/api/voice-tts",
        "/api/voices",
        "/api/voice-audio/{file_name}",
    } & paths
