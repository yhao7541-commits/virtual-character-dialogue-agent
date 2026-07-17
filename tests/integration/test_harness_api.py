from fastapi.testclient import TestClient

from app.api.schemas import HarnessRunResult
from app.main import create_app


def test_harness_api_runs_suite_and_returns_summary() -> None:
    client = TestClient(create_app())

    response = client.post("/api/harness/run", json={"suite": "skill_routing"})

    assert response.status_code == 200
    payload = HarnessRunResult.model_validate(response.json())
    assert payload.suite_name == "skill_routing"
    assert 0 <= payload.score <= 1
    assert "scores" in payload.report

