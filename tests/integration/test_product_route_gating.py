from __future__ import annotations

import builtins
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main as main_module
from app.core.config import Settings
from app.db.session import create_session_factory
from app.main import create_app, register_routers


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
    assert all(path == "/health" or path.startswith("/api/v1") for path in paths)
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
        "/api/voices/{voice_id}",
        "/api/voice-audio/{file_name}",
    } & paths


def test_disabled_developer_routes_do_not_import_legacy_api_modules(monkeypatch) -> None:
    legacy_modules = {
        "app.api.characters",
        "app.api.chat",
        "app.api.harness",
        "app.api.memory",
        "app.api.voice",
    }
    for module_name in legacy_modules:
        monkeypatch.delitem(sys.modules, module_name, raising=False)
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name in legacy_modules:
            raise AssertionError(f"legacy module imported: {name}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    register_routers(
        FastAPI(),
        settings=Settings(developer_routes_enabled=False),
    )


def test_create_app_relies_on_get_settings_validation_for_default_path(monkeypatch) -> None:
    resolved_settings = Settings()
    get_settings_calls: list[None] = []
    direct_validation_calls: list[Settings] = []
    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: get_settings_calls.append(None) or resolved_settings,
    )
    monkeypatch.setattr(
        main_module,
        "validate_settings",
        direct_validation_calls.append,
    )

    create_app(
        orchestrator=object(),
        character_manager=object(),
        session_factory=create_session_factory("sqlite:///:memory:"),
    )

    assert get_settings_calls == [None]
    assert direct_validation_calls == []


def test_create_app_validates_explicit_settings_once(monkeypatch) -> None:
    explicit_settings = Settings()
    validation_calls: list[Settings] = []
    monkeypatch.setattr(main_module, "validate_settings", validation_calls.append)

    create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=explicit_settings,
        session_factory=create_session_factory("sqlite:///:memory:"),
    )

    assert validation_calls == [explicit_settings]
