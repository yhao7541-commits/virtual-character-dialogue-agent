from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_create_app_returns_fastapi_app() -> None:
    app = create_app()

    assert isinstance(app, FastAPI)
    assert app.title == "Local Character Voice Agent"


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_and_background_worker(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        llm_provider="mock",
        rag_provider="existing",
        background_job_poll_interval_ms=10,
    )

    with TestClient(create_app(settings=settings)) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["database"] == "ok"
    assert payload["background_jobs"]["enabled"] is True
    assert payload["background_jobs"]["worker_running"] is True


def test_readiness_is_unavailable_when_enabled_worker_is_stopped(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        llm_provider="mock",
        rag_provider="existing",
    )
    client = TestClient(create_app(settings=settings))

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_docs_endpoint_is_available() -> None:
    client = TestClient(create_app())

    response = client.get("/docs")

    assert response.status_code == 200

