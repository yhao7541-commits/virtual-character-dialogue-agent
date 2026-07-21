from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import ProductGeneration
from app.companion.constants import load_companion_persona
from app.companion.memory_service import MemoryCandidate
from app.companion.modes import SupportModeClassification
from app.core.config import Settings
from app.db.base import Base
from app.db.models import CompanionMemory
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


class Classifier:
    def classify(self, text: str) -> SupportModeClassification:
        return SupportModeClassification("listen", None, 0.9, "inferred")


class Generator:
    async def generate_product_reply(self, messages) -> ProductGeneration:
        return ProductGeneration("我在听，你可以慢慢说。", 8, "mock", "test")


class Extractor:
    def extract(
        self,
        user_message: str,
        assistant_reply: str,
    ) -> list[MemoryCandidate]:
        del user_message, assistant_reply
        return [
            MemoryCandidate(
                kind="follow_up",
                content="面试",
                reason_code="explicit_follow_up",
                follow_up_at=datetime.now(UTC) + timedelta(days=1),
            )
        ]


@pytest.fixture
def product_client(tmp_path: Path):
    factory = create_session_factory(
        f"sqlite:///{(tmp_path / 'companion-flow.db').as_posix()}"
    )
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    app = create_app(
        orchestrator=Generator(),
        character_manager=object(),
        classifier=Classifier(),
        extractor=Extractor(),
        persona=load_companion_persona(),
        settings=Settings(),
        session_factory=factory,
    )
    with TestClient(app) as client:
        yield client, factory
    engine.dispose()


def register_and_onboard(client: TestClient, email: str) -> dict[str, str]:
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "adult_confirmed": True,
            "terms_version": "v1",
            "privacy_version": "v1",
        },
    )
    assert registered.status_code == 201
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    onboarded = client.post(
        "/api/v1/onboarding",
        headers=headers,
        json={
            "companion_name": "晚星",
            "support_preference": "listen",
            "ai_disclosure_acknowledged": True,
        },
    )
    assert onboarded.status_code == 200
    return headers


def test_companion_flow_persists_owner_data_and_completes_follow_up(
    product_client,
) -> None:
    client, factory = product_client
    owner_headers = register_and_onboard(client, "owner@example.com")
    stranger_headers = register_and_onboard(client, "stranger@example.com")

    created = client.post(
        "/api/v1/conversations",
        headers=owner_headers,
        json={"companion_id": "character_001"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    current = client.get(
        "/api/v1/conversations/current",
        headers=owner_headers,
        params={"companion_id": "character_001"},
    )
    assert current.status_code == 200
    assert current.json()["id"] == conversation_id

    chatted = client.post(
        "/api/v1/chat",
        headers=owner_headers,
        json={
            "conversation_id": conversation_id,
            "request_id": str(uuid4()),
            "message": "请明天提醒我面试后回来聊聊",
        },
    )
    assert chatted.status_code == 200
    proposal_id = chatted.json()["memory_proposals"][0]["id"]
    messages = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=owner_headers,
    )
    assert messages.status_code == 200
    assert [item["role"] for item in messages.json()["items"]] == [
        "user",
        "assistant",
    ]

    approved = client.patch(
        f"/api/v1/memory-proposals/{proposal_id}",
        headers=owner_headers,
        json={"content": "面试结束后问问我的感受"},
    )
    assert approved.status_code == 200
    memory_id = approved.json()["id"]
    with factory.begin() as session:
        memory = session.get(CompanionMemory, memory_id)
        assert memory is not None
        memory.follow_up_at = datetime.now(UTC) - timedelta(minutes=1)

    due = client.get("/api/v1/follow-ups/due", headers=owner_headers)
    assert due.status_code == 200
    assert [item["id"] for item in due.json()["items"]] == [memory_id]
    shown = client.post(
        f"/api/v1/follow-ups/{memory_id}/show",
        headers=owner_headers,
    )
    assert shown.status_code == 200
    assert shown.json()["follow_up_status"] == "shown"

    continued = client.post(
        "/api/v1/chat",
        headers=owner_headers,
        json={
            "conversation_id": conversation_id,
            "request_id": str(uuid4()),
            "message": "面试结束了，比预想顺利",
            "follow_up_memory_id": memory_id,
        },
    )
    assert continued.status_code == 200
    memories = client.get("/api/v1/memories", headers=owner_headers)
    stored = next(item for item in memories.json()["items"] if item["id"] == memory_id)
    assert stored["follow_up_status"] == "completed"

    assert client.get(
        "/api/v1/conversations/current",
        headers=stranger_headers,
        params={"companion_id": "character_001"},
    ).status_code == 404
    assert client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=stranger_headers,
    ).status_code == 404
    assert client.get(
        "/api/v1/memory-proposals",
        headers=stranger_headers,
    ).json()["items"] == []
    assert client.post(
        f"/api/v1/memory-proposals/{proposal_id}/approve",
        headers=stranger_headers,
    ).status_code == 404
    assert client.get(
        "/api/v1/memories",
        headers=stranger_headers,
    ).json()["items"] == []
    assert client.patch(
        f"/api/v1/memories/{memory_id}",
        headers=stranger_headers,
        json={"content": "不应可见"},
    ).status_code == 404
    assert client.get(
        "/api/v1/follow-ups/due",
        headers=stranger_headers,
    ).json()["items"] == []
    assert client.post(
        f"/api/v1/follow-ups/{memory_id}/show",
        headers=stranger_headers,
    ).status_code == 404
