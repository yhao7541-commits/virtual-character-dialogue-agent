import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.product.store import ProductStore


def test_production_can_disable_legacy_api_and_serve_built_frontend(
    tmp_path: Path,
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>角色回声</h1>", encoding="utf-8")
    settings = Settings(
        app_env="production",
        legacy_api_enabled=False,
        web_dist_dir=str(dist),
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        llm_provider="mock",
        rag_provider="existing",
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )

    assert client.get("/").text == "<h1>角色回声</h1>"
    assert client.post("/api/chat", json={}).status_code in {404, 405}
    assert client.get("/api/characters").status_code == 404
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/health").status_code == 200


def test_request_id_is_returned_and_access_log_omits_query_secrets(
    tmp_path: Path,
    caplog,
) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        llm_provider="mock",
        rag_provider="existing",
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )

    with caplog.at_level(logging.INFO, logger="app.access"):
        response = client.get(
            "/health?token=must-not-appear",
            headers={"X-Request-ID": "request_12345678"},
        )

    assert response.headers["X-Request-ID"] == "request_12345678"
    access_log = next(
        record.message
        for record in caplog.records
        if "request_completed" in record.message
    )
    assert "request_12345678" in access_log
    assert "GET" in access_log
    assert "/health" in access_log
    assert "must-not-appear" not in access_log


def test_invalid_request_id_is_replaced(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        llm_provider="mock",
        rag_provider="existing",
    )
    client = TestClient(
        create_app(
            settings=settings,
            product_store=ProductStore(tmp_path / "app.db"),
        )
    )

    response = client.get("/health", headers={"X-Request-ID": "bad id"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "bad id"
    assert len(response.headers["X-Request-ID"]) >= 16


def test_github_actions_release_gate_contract() -> None:
    workflow_path = Path(".github/workflows/ci.yml")
    assert workflow_path.is_file()
    workflow = workflow_path.read_text(encoding="utf-8")

    for expected in (
        "pull_request:",
        "python -m pytest -q",
        "python -m ruff check app tests",
        "python -m harness.runners.run_all",
        "npm run build --prefix web",
        "docker build",
    ):
        assert expected in workflow
    assert 'VITE_VOICE_ENABLED: "true"' in workflow
    assert "--build-arg VITE_VOICE_ENABLED=true" in workflow

    ruff_config = Path("pyproject.toml").read_text(encoding="utf-8")
    assert 'select = ["E4", "E7", "E9", "F"]' in ruff_config


def test_railway_voice_deployment_contract() -> None:
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "ARG VITE_VOICE_ENABLED=false" in dockerfile
    assert "ENV VITE_VOICE_ENABLED=${VITE_VOICE_ENABLED}" in dockerfile

    railway_config = json.loads(Path("railway.json").read_text(encoding="utf-8"))
    assert railway_config["build"] == {
        "builder": "DOCKERFILE",
        "dockerfilePath": "Dockerfile",
    }
    assert railway_config["deploy"] == {
        "numReplicas": 1,
        "healthcheckPath": "/ready",
        "healthcheckTimeout": 300,
        "restartPolicyType": "ON_FAILURE",
        "restartPolicyMaxRetries": 3,
    }
