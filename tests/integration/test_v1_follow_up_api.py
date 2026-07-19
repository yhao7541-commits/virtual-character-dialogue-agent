from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.base import Base
from app.db.models import CompanionMemory, Conversation, MemoryProposal, Message
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


@pytest.fixture
def product_client(tmp_path: Path):
    factory = create_session_factory(f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    app = create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=Settings(),
        session_factory=factory,
    )
    with TestClient(app) as client:
        yield client, factory
    engine.dispose()


def register(client: TestClient, email: str) -> tuple[str, str]:
    result = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "adult_confirmed": True,
            "terms_version": "v1",
            "privacy_version": "v1",
        },
    )
    return result.json()["access_token"], result.json()["user"]["id"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def seed_memory(
    factory,
    user_id: str,
    *,
    follow_up_at: datetime,
    status: str = "pending",
) -> CompanionMemory:
    with factory.begin() as session:
        conversation = session.execute(
            select(Conversation).where(
                Conversation.user_id == user_id,
                Conversation.companion_id == "character_001",
            )
        ).scalar_one_or_none()
        if conversation is None:
            conversation = Conversation(
                user_id=user_id,
                companion_id="character_001",
            )
            session.add(conversation)
            session.flush()
        message = Message(
            conversation_id=conversation.id,
            role="user",
            content="source",
        )
        session.add(message)
        session.flush()
        proposal = MemoryProposal(
            user_id=user_id,
            companion_id="character_001",
            source_message_id=message.id,
            kind="follow_up",
            content="ask how the event went",
            reason_code="explicit_follow_up",
            follow_up_at=follow_up_at,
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
            follow_up_at=follow_up_at,
            follow_up_status=status,
        )
        session.add(memory)
        session.flush()
    return memory


def test_due_show_and_dismiss_api_flow_does_not_leak_owner(product_client) -> None:
    client, factory = product_client
    token, user_id = register(client, "owner@example.com")
    first = seed_memory(
        factory,
        user_id,
        follow_up_at=datetime.now(UTC) - timedelta(minutes=2),
    )
    second = seed_memory(
        factory,
        user_id,
        follow_up_at=datetime.now(UTC) - timedelta(minutes=1),
    )

    due = client.get("/api/v1/follow-ups/due", headers=bearer(token))
    shown = client.post(
        f"/api/v1/follow-ups/{first.id}/show",
        headers=bearer(token),
    )
    repeated = client.post(
        f"/api/v1/follow-ups/{first.id}/show",
        headers=bearer(token),
    )
    dismissed = client.post(
        f"/api/v1/follow-ups/{first.id}/dismiss",
        headers=bearer(token),
    )

    assert due.status_code == 200
    assert due.json()["next_cursor"] is None
    assert [item["id"] for item in due.json()["items"]] == [first.id]
    assert second.id not in due.text
    assert shown.status_code == repeated.status_code == dismissed.status_code == 200
    assert shown.json()["follow_up_status"] == "shown"
    assert repeated.json()["follow_up_shown_at"] == shown.json()["follow_up_shown_at"]
    assert dismissed.json()["follow_up_status"] == "dismissed"
    assert "user_id" not in due.text + shown.text + dismissed.text
    assert "proposal_id" not in due.text + shown.text + dismissed.text


def test_follow_up_api_errors_auth_validation_and_owner_isolation(
    product_client,
) -> None:
    client, factory = product_client
    owner_token, owner_id = register(client, "owner@example.com")
    stranger_token, _ = register(client, "stranger@example.com")
    future = seed_memory(
        factory,
        owner_id,
        follow_up_at=datetime.now(UTC) + timedelta(days=1),
    )
    completed = seed_memory(
        factory,
        owner_id,
        follow_up_at=datetime.now(UTC) - timedelta(days=1),
        status="completed",
    )

    unavailable = client.post(
        f"/api/v1/follow-ups/{future.id}/show",
        headers=bearer(owner_token),
    )
    resolved = client.post(
        f"/api/v1/follow-ups/{completed.id}/dismiss",
        headers=bearer(owner_token),
    )
    foreign = client.post(
        f"/api/v1/follow-ups/{future.id}/dismiss",
        headers=bearer(stranger_token),
    )

    assert unavailable.status_code == 409
    assert unavailable.json() == {"detail": "follow_up_unavailable"}
    assert resolved.status_code == 409
    assert resolved.json() == {"detail": "follow_up_resolved"}
    assert foreign.status_code == 404
    assert client.get("/api/v1/follow-ups/due").status_code == 401
    assert client.get(
        "/api/v1/follow-ups/due",
        headers=bearer(owner_token),
        params={"limit": 0},
    ).status_code == 422
    assert client.get(
        "/api/v1/follow-ups/due",
        headers=bearer(owner_token),
        params={"limit": 11},
    ).status_code == 422
