from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agent.orchestrator import ProductGeneration
from app.companion.constants import load_companion_persona
from app.companion.modes import SupportModeClassification
from app.core.config import Settings
from app.db.base import Base
from app.db.models import ChatRequest, CompanionMemory, MemoryProposal, Message, User
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


class Classifier:
    def classify(self, text):
        return SupportModeClassification("listen", None, 0.9, "inferred")


class Generator:
    def __init__(self):
        self.calls = 0

    async def generate_product_reply(self, messages):
        self.calls += 1
        return ProductGeneration("I am listening.", 5, "mock", "test")


class Extractor:
    def extract(self, user_message, assistant_reply):
        return []


@pytest.fixture
def product_client(tmp_path: Path):
    factory = create_session_factory(f"sqlite:///{(tmp_path / 'chat-api.db').as_posix()}")
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    generator = Generator()
    app = create_app(
        orchestrator=generator,
        character_manager=object(),
        classifier=Classifier(),
        extractor=Extractor(),
        persona=load_companion_persona(),
        settings=Settings(),
        session_factory=factory,
    )
    with TestClient(app) as client:
        yield client, generator, factory
    engine.dispose()


def register_and_onboard(client: TestClient, email: str):
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "adult_confirmed": True,
            "terms_version": "v1",
            "privacy_version": "v1",
        },
    ).json()
    token = registered["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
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
    conversation = client.post(
        "/api/v1/conversations",
        headers=headers,
        json={"companion_id": "character_001"},
    ).json()
    return headers, conversation["id"]


def test_chat_requires_valid_companion_name_before_starting_request(
    product_client,
) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(client, "nameless@example.com")
    user_id = client.get("/api/v1/me", headers=headers).json()["id"]
    with factory.begin() as session:
        stored_user = session.get(User, user_id)
        assert stored_user is not None
        stored_user.companion_name = None

    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            "conversation_id": conversation_id,
            "request_id": str(uuid4()),
            "message": "hello",
        },
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "onboarding_required"}
    assert generator.calls == 0
    with factory() as session:
        request_count = session.scalar(select(func.count()).select_from(ChatRequest))
    assert request_count == 0


def test_chat_api_replays_committed_response_without_regeneration(product_client) -> None:
    client, generator, _ = product_client
    headers, conversation_id = register_and_onboard(client, "owner@example.com")
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "  rough day  ",
    }

    first = client.post("/api/v1/chat", headers=headers, json=payload)
    replay = client.post("/api/v1/chat", headers=headers, json=payload)

    assert first.status_code == replay.status_code == 200
    assert replay.json() == first.json()
    assert generator.calls == 1
    assert set(first.json()) == {
        "request_id",
        "conversation_id",
        "support_mode",
        "support_mode_source",
        "user_message",
        "assistant_message",
        "memory_proposals",
    }
    assert first.json()["user_message"]["content"] == "rough day"
    assert "user_id" not in first.text


def test_chat_api_validates_schema_auth_and_owner_without_leaking(product_client) -> None:
    client, _, _ = product_client
    owner_headers, conversation_id = register_and_onboard(
        client, "owner2@example.com"
    )
    stranger_headers, _ = register_and_onboard(client, "stranger@example.com")
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "hello",
    }

    assert client.post("/api/v1/chat", json=payload).status_code == 401
    foreign = client.post("/api/v1/chat", headers=stranger_headers, json=payload)
    unknown = client.post(
        "/api/v1/chat",
        headers=stranger_headers,
        json={**payload, "conversation_id": str(uuid4()), "request_id": str(uuid4())},
    )
    extra = client.post(
        "/api/v1/chat",
        headers=owner_headers,
        json={**payload, "user_id": str(uuid4())},
    )
    blank = client.post(
        "/api/v1/chat",
        headers=owner_headers,
        json={**payload, "request_id": str(uuid4()), "message": "   "},
    )

    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json() == {"detail": "conversation_not_found"}
    assert extra.status_code == blank.status_code == 422


def test_chat_api_distinguishes_missing_and_unavailable_follow_up(
    product_client,
) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(client, "followup@example.com")
    user_id = client.get("/api/v1/me", headers=headers).json()["id"]
    now = datetime.now(UTC)
    with factory.begin() as session:
        source = Message(
            conversation_id=conversation_id,
            role="user",
            content="future event",
        )
        session.add(source)
        session.flush()
        proposal = MemoryProposal(
            user_id=user_id,
            companion_id="character_001",
            source_message_id=source.id,
            kind="follow_up",
            content="future event",
            reason_code="explicit_follow_up",
            follow_up_at=now + timedelta(hours=1),
            status="approved",
        )
        session.add(proposal)
        session.flush()
        memory = CompanionMemory(
            user_id=user_id,
            companion_id="character_001",
            proposal_id=proposal.id,
            kind="follow_up",
            content=proposal.content,
            follow_up_at=proposal.follow_up_at,
            follow_up_status="pending",
        )
        session.add(memory)
        session.flush()
        memory_id = memory.id

    base = {
        "conversation_id": conversation_id,
        "message": "hello",
    }
    missing = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            **base,
            "request_id": str(uuid4()),
            "follow_up_memory_id": str(uuid4()),
        },
    )
    future = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            **base,
            "request_id": str(uuid4()),
            "follow_up_memory_id": memory_id,
        },
    )
    with factory.begin() as session:
        session.get(CompanionMemory, memory_id).follow_up_status = "completed"
    completed = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            **base,
            "request_id": str(uuid4()),
            "follow_up_memory_id": memory_id,
        },
    )
    with factory.begin() as session:
        stored = session.get(CompanionMemory, memory_id)
        stored.follow_up_status = "pending"
        stored.deleted_at = now
    deleted = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            **base,
            "request_id": str(uuid4()),
            "follow_up_memory_id": memory_id,
        },
    )

    assert missing.status_code == deleted.status_code == 404
    assert missing.json() == deleted.json() == {"detail": "follow_up_not_found"}
    assert future.status_code == completed.status_code == 409
    assert future.json() == completed.json() == {"detail": "follow_up_unavailable"}
    assert generator.calls == 0
