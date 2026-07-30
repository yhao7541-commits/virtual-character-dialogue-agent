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

    ruff_config = Path("pyproject.toml").read_text(encoding="utf-8")
    assert 'select = ["E4", "E7", "E9", "F"]' in ruff_config
