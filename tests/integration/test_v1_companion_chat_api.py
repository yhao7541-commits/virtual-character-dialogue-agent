from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agent.orchestrator import ProductGeneration
from app.api.v1.chat import get_chat_service
from app.companion.chat_service import ChatService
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
        self.message_calls = []

    async def generate_product_reply(self, messages):
        self.calls += 1
        self.message_calls.append(messages)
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


def test_reconcile_recovers_committed_response_without_regeneration(
    product_client,
) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(client, "reconcile@example.com")
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "rough day",
    }

    first = client.post("/api/v1/chat", headers=headers, json=payload)
    reconciled = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=headers,
        json=payload,
    )
    replay = client.post("/api/v1/chat", headers=headers, json=payload)

    assert first.status_code == reconciled.status_code == replay.status_code == 200
    assert reconciled.json() == {"status": "succeeded", "result": first.json()}
    assert replay.json() == first.json()
    assert generator.calls == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Message)) == 2


def test_reconcile_is_owner_scoped_read_only_and_rejects_mismatches(
    product_client,
) -> None:
    client, generator, factory = product_client
    owner_headers, conversation_id = register_and_onboard(
        client, "reconcile-owner@example.com"
    )
    stranger_headers, _ = register_and_onboard(
        client, "reconcile-stranger@example.com"
    )
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "hello",
    }
    assert client.post("/api/v1/chat", headers=owner_headers, json=payload).status_code == 200

    foreign = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=stranger_headers,
        json=payload,
    )
    missing_id = str(uuid4())
    missing_payload = {**payload, "request_id": missing_id}
    missing = client.post(
        f"/api/v1/chat-requests/{missing_id}/reconcile",
        headers=owner_headers,
        json=missing_payload,
    )
    mismatch = client.post(
        f"/api/v1/chat-requests/{uuid4()}/reconcile",
        headers=owner_headers,
        json=payload,
    )
    conflict = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=owner_headers,
        json={**payload, "message": "different"},
    )

    assert foreign.status_code == 404
    assert foreign.json() == {"detail": "conversation_not_found"}
    assert missing.status_code == 200
    assert missing.json() == {"status": "not_found"}
    assert mismatch.status_code == conflict.status_code == 409
    assert mismatch.json() == conflict.json() == {"detail": "request_id_conflict"}
    assert generator.calls == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ChatRequest)) == 1


def test_reconcile_distinguishes_fresh_and_stale_in_progress(product_client) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(client, "pending@example.com")
    user_id = client.get("/api/v1/me", headers=headers).json()["id"]
    request_id = str(uuid4())
    payload = {
        "conversation_id": conversation_id,
        "request_id": request_id,
        "message": "waiting",
    }
    fingerprint = ChatService.request_fingerprint(
        conversation_id, payload["message"], None, None
    )
    with factory.begin() as session:
        session.add(
            ChatRequest(
                user_id=user_id,
                request_id=request_id,
                request_fingerprint=fingerprint,
                conversation_id=conversation_id,
                support_mode_source="error_fallback",
                status="in_progress",
                created_at=datetime.now(UTC),
            )
        )

    fresh = client.post(
        f"/api/v1/chat-requests/{request_id}/reconcile",
        headers=headers,
        json=payload,
    )
    assert fresh.status_code == 200
    assert fresh.json()["status"] == "in_progress"
    assert 1 <= fresh.json()["retry_after_seconds"] <= 300
    with factory.begin() as session:
        session.scalar(select(ChatRequest)).created_at = datetime.now(UTC) - timedelta(
            seconds=300
        )
    stale = client.post(
        f"/api/v1/chat-requests/{request_id}/reconcile",
        headers=headers,
        json=payload,
    )

    assert stale.status_code == 200
    assert stale.json() == {
        "status": "failed",
        "failure_code": "request_abandoned",
    }
    assert generator.calls == 0
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Message)) == 0


def test_reconcile_reports_provider_failure_after_failed_state_commits(
    product_client,
) -> None:
    client, generator, _ = product_client
    headers, conversation_id = register_and_onboard(client, "provider@example.com")

    async def fail_provider(messages):
        generator.calls += 1
        raise RuntimeError("private provider detail")

    generator.generate_product_reply = fail_provider
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "hello",
    }

    failed = client.post("/api/v1/chat", headers=headers, json=payload)
    reconciled = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=headers,
        json=payload,
    )

    assert failed.status_code == 503
    assert failed.json() == {"detail": "reply_provider_failed"}
    assert reconciled.status_code == 200
    assert reconciled.json() == {
        "status": "failed",
        "failure_code": "reply_provider_failed",
    }
    assert generator.calls == 1


def test_reconcile_reports_final_persistence_failure(product_client) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(
        client, "persistence@example.com"
    )

    class FailingMemoryService:
        def create_proposals_in_session(self, session, user_id, source_id, candidates):
            raise RuntimeError("database write failed")

    service = ChatService(
        factory,
        classifier=client.app.state.support_mode_classifier,
        reply_generator=client.app.state.orchestrator,
        extractor=client.app.state.memory_proposal_extractor,
        persona=client.app.state.companion_persona,
        memory_service=FailingMemoryService(),
        settings=client.app.state.settings,
    )
    client.app.dependency_overrides[get_chat_service] = lambda: service
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "hello",
    }

    failed = client.post("/api/v1/chat", headers=headers, json=payload)
    reconciled = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=headers,
        json=payload,
    )

    assert failed.status_code == 503
    assert failed.json() == {"detail": "persistence_failed"}
    assert reconciled.json() == {
        "status": "failed",
        "failure_code": "persistence_failed",
    }
    assert generator.calls == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Message)) == 0


def test_reconcile_does_not_invent_failure_when_failed_state_write_is_lost(
    product_client,
) -> None:
    client, generator, factory = product_client
    headers, conversation_id = register_and_onboard(
        client, "failed-write@example.com"
    )

    async def fail_provider(messages):
        generator.calls += 1
        raise RuntimeError("private provider detail")

    generator.generate_product_reply = fail_provider
    service = ChatService(
        factory,
        classifier=client.app.state.support_mode_classifier,
        reply_generator=generator,
        extractor=client.app.state.memory_proposal_extractor,
        persona=client.app.state.companion_persona,
        settings=client.app.state.settings,
    )
    service._mark_failed = lambda *args, **kwargs: None
    client.app.dependency_overrides[get_chat_service] = lambda: service
    payload = {
        "conversation_id": conversation_id,
        "request_id": str(uuid4()),
        "message": "hello",
    }

    failed = client.post("/api/v1/chat", headers=headers, json=payload)
    fresh = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=headers,
        json=payload,
    )

    assert failed.status_code == 503
    assert fresh.json()["status"] == "in_progress"
    with factory.begin() as session:
        session.scalar(select(ChatRequest)).created_at = datetime.now(UTC) - timedelta(
            seconds=300
        )
    stale = client.post(
        f"/api/v1/chat-requests/{payload['request_id']}/reconcile",
        headers=headers,
        json=payload,
    )
    assert stale.json() == {
        "status": "failed",
        "failure_code": "request_abandoned",
    }
    assert generator.calls == 1
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Message)) == 0


def test_three_distinct_requests_build_context_from_committed_turns(
    product_client,
) -> None:
    client, generator, _ = product_client
    headers, conversation_id = register_and_onboard(client, "history@example.com")

    for message in ("first", "second", "third"):
        response = client.post(
            "/api/v1/chat",
            headers=headers,
            json={
                "conversation_id": conversation_id,
                "request_id": str(uuid4()),
                "message": message,
            },
        )
        assert response.status_code == 200

    third_context = [str(item.content) for item in generator.message_calls[2]]
    first_index = third_context.index("first")
    first_reply_index = third_context.index("I am listening.", first_index)
    second_index = third_context.index("second", first_reply_index)
    second_reply_index = third_context.index("I am listening.", second_index)
    assert first_index < first_reply_index < second_index < second_reply_index
    assert third_context[-1] == "third"


def test_chat_api_validates_schema_auth_and_owner_without_leaking(product_client) -> None:
    client, _, factory = product_client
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
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ChatRequest)) == 0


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
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ChatRequest)) == 0
