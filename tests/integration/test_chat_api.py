import asyncio
from typing import Any

from fastapi.testclient import TestClient

from app.api.schemas import ChatResponse
from app.core.config import Settings
from app.main import create_app


class FakeOrchestrator:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    async def chat(
        self,
        *,
        user_id: str,
        character_id: str,
        conversation_id: str,
        message: str,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "user_id": user_id,
                "character_id": character_id,
                "conversation_id": conversation_id,
                "message": message,
            }
        )
        return {
            "reply": f"fake reply to {message}",
            "rag_used": False,
            "rag_chunks": [],
            "memory_updates": {},
            "trace": [
                {
                    "skill": "llm.generate",
                    "status": "ok",
                    "latency_ms": 1,
                    "summary": {"source": "fake"},
                }
            ],
        }


class RaisingOrchestrator:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    async def chat(
        self,
        *,
        user_id: str,
        character_id: str,
        conversation_id: str,
        message: str,
    ) -> dict[str, Any]:
        raise self.exc


def test_chat_endpoint_forwards_payload_to_orchestrator_and_returns_contract() -> None:
    fake_orchestrator = FakeOrchestrator()
    app = create_app(orchestrator=fake_orchestrator)
    client = TestClient(app)

    response = client.post(
        "/api/chat",
        json={
            "user_id": " local_user ",
            "character_id": " character_001 ",
            "message": " 你好 ",
        },
    )

    assert response.status_code == 200
    assert fake_orchestrator.calls == [
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": fake_orchestrator.calls[0]["conversation_id"],
            "message": "你好",
        }
    ]
    assert fake_orchestrator.calls[0]["conversation_id"].startswith("conversation_")
    assert fake_orchestrator.calls[0]["conversation_id"] != "default_conversation"
    assert ChatResponse.model_validate(response.json()).reply == "fake reply to 你好"


def test_chat_endpoint_forwards_explicit_conversation_id() -> None:
    fake_orchestrator = FakeOrchestrator()
    app = create_app(orchestrator=fake_orchestrator)
    client = TestClient(app)

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_001",
            "message": "继续",
        },
    )

    assert response.status_code == 200
    assert fake_orchestrator.calls[0]["conversation_id"] == "conversation_001"


def test_chat_endpoint_runs_default_mock_orchestrator() -> None:
    client = TestClient(create_app(settings=Settings(llm_provider="mock", rag_provider="existing")))

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "message": "ping",
        },
    )

    assert response.status_code == 200
    assert ChatResponse.model_validate(response.json()).reply == "Mock reply: ping"


def test_chat_endpoint_reports_missing_required_fields() -> None:
    client = TestClient(create_app())

    response = client.post("/api/chat", json={})

    assert response.status_code == 422
    detail = response.json()["detail"]
    missing_fields = {error["loc"][-1] for error in detail}

    assert {"user_id", "character_id", "message"} <= missing_fields


def test_get_orchestrator_uses_app_state_without_global_lru_cache() -> None:
    from app.api.chat import get_orchestrator

    assert not hasattr(get_orchestrator, "cache_info")

    fake_orchestrator = FakeOrchestrator()
    app = create_app(orchestrator=fake_orchestrator)
    client = TestClient(app)

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "message": "state scoped",
        },
    )

    assert response.status_code == 200
    assert fake_orchestrator.calls[0]["message"] == "state scoped"


def test_chat_endpoint_translates_value_error_to_400() -> None:
    client = TestClient(create_app(orchestrator=RaisingOrchestrator(ValueError("bad chat"))))

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "message": "trigger",
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "bad chat"}


def test_chat_endpoint_translates_unexpected_error_to_500_without_leaking_detail() -> None:
    client = TestClient(
        create_app(orchestrator=RaisingOrchestrator(RuntimeError("internal secret")))
    )

    response = client.post(
        "/api/chat",
        json={
            "user_id": "local_user",
            "character_id": "character_001",
            "message": "trigger",
        },
    )

    assert response.status_code == 500
    assert response.json() == {"detail": "Chat request failed"}


def test_chat_route_returns_mapping_and_leaves_response_validation_to_fastapi(monkeypatch) -> None:
    from app.api import chat as chat_api
    from app.api.schemas import ChatRequest

    def fail_if_called(result):
        raise AssertionError("route should not call ChatResponse.model_validate directly")

    fake_orchestrator = FakeOrchestrator()
    monkeypatch.setattr(chat_api.ChatResponse, "model_validate", fail_if_called)

    result = asyncio.run(
        chat_api.chat(
            ChatRequest(
                user_id="local_user",
                character_id="character_001",
                message="single validation",
            ),
            fake_orchestrator,
        ),
    )

    assert result["reply"] == "fake reply to single validation"
