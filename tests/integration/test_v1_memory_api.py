from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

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


def register(client, email):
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


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def seed_proposal(factory, user_id, *, content="likes tea", follow_up_at=None):
    with factory.begin() as session:
        conversation = session.execute(
            select(Conversation).where(
                Conversation.user_id == user_id,
                Conversation.companion_id == "character_001",
                Conversation.status == "active",
            )
        ).scalar_one_or_none()
        if conversation is None:
            conversation = Conversation(
                user_id=user_id,
                companion_id="character_001",
            )
            session.add(conversation)
            session.flush()
        message = Message(conversation_id=conversation.id, role="user", content="source")
        session.add(message)
        session.flush()
        item = MemoryProposal(
            user_id=user_id,
            companion_id="character_001",
            source_message_id=message.id,
            kind="preference",
            content=content,
            reason_code="stated_preference",
            follow_up_at=follow_up_at,
        )
        session.add(item)
    return item


def test_full_proposal_and_memory_route_flow(product_client) -> None:
    client, factory = product_client
    token, user_id = register(client, "owner@example.com")
    item = seed_proposal(factory, user_id)

    listed = client.get("/api/v1/memory-proposals", headers=bearer(token))
    approved = client.post(
        f"/api/v1/memory-proposals/{item.id}/approve", headers=bearer(token)
    )
    repeated = client.post(
        f"/api/v1/memory-proposals/{item.id}/approve", headers=bearer(token)
    )
    patched = client.patch(
        f"/api/v1/memories/{approved.json()['id']}",
        headers=bearer(token),
        json={"content": "  likes   green tea "},
    )
    memories = client.get("/api/v1/memories", headers=bearer(token))
    deleted = client.delete(
        f"/api/v1/memories/{approved.json()['id']}", headers=bearer(token)
    )

    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == item.id
    assert approved.status_code == repeated.status_code == 200
    assert approved.json() == repeated.json()
    assert patched.status_code == 200
    assert patched.json()["content"] == "likes green tea"
    assert set(listed.json()["items"][0]) == {
        "id", "companion_id", "kind", "content", "reason_code", "follow_up_at",
        "status", "created_at", "resolved_at",
    }
    assert set(approved.json()) == {
        "id", "companion_id", "kind", "content", "follow_up_at",
        "follow_up_status", "follow_up_shown_at", "follow_up_resolved_at",
        "created_at", "updated_at",
    }
    assert set(patched.json()) == set(approved.json())
    assert listed.json()["items"][0]["companion_id"] == "character_001"
    assert approved.json()["companion_id"] == "character_001"
    assert approved.json()["follow_up_shown_at"] is None
    assert approved.json()["follow_up_resolved_at"] is None
    assert "user_id" not in listed.text
    assert "user_id" not in approved.text
    assert "proposal_id" not in approved.text
    assert memories.json()["items"] == [patched.json()]
    assert deleted.status_code == 204
    assert client.delete(
        f"/api/v1/memories/{approved.json()['id']}", headers=bearer(token)
    ).status_code == 404


def test_edit_reject_conflicts_validation_and_extra_forbid(product_client) -> None:
    client, factory = product_client
    token, user_id = register(client, "owner@example.com")
    edited_item = seed_proposal(factory, user_id)
    rejected_item = seed_proposal(factory, user_id, content="likes walks")
    future = datetime.now(UTC) + timedelta(days=2)

    edited = client.patch(
        f"/api/v1/memory-proposals/{edited_item.id}",
        headers=bearer(token),
        json={"content": "  trip   tomorrow ", "follow_up_at": future.isoformat()},
    )
    conflict = client.post(
        f"/api/v1/memory-proposals/{edited_item.id}/reject", headers=bearer(token)
    )
    rejected = client.post(
        f"/api/v1/memory-proposals/{rejected_item.id}/reject", headers=bearer(token)
    )
    invalid = client.patch(
        f"/api/v1/memory-proposals/{rejected_item.id}",
        headers=bearer(token),
        json={"follow_up_at": "2026-07-20T00:00:00"},
    )
    extra = client.patch(
        f"/api/v1/memory-proposals/{rejected_item.id}",
        headers=bearer(token),
        json={"content": "x", "user_id": user_id},
    )

    assert edited.status_code == 200
    assert edited.json()["content"] == "trip tomorrow"
    assert set(edited.json()) == {
        "id", "companion_id", "kind", "content", "follow_up_at",
        "follow_up_status", "follow_up_shown_at", "follow_up_resolved_at",
        "created_at", "updated_at",
    }
    assert "user_id" not in edited.text
    assert "proposal_id" not in edited.text
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "proposal_resolved"}
    assert rejected.status_code == 200
    assert invalid.status_code == 422
    assert extra.status_code == 422


def test_owner_isolation_sensitive_errors_cursor_and_auth(product_client) -> None:
    client, factory = product_client
    owner_token, owner_id = register(client, "owner@example.com")
    stranger_token, _ = register(client, "stranger@example.com")
    item = seed_proposal(factory, owner_id)

    foreign = client.post(
        f"/api/v1/memory-proposals/{item.id}/approve", headers=bearer(stranger_token)
    )
    sensitive = client.patch(
        f"/api/v1/memory-proposals/{item.id}",
        headers=bearer(owner_token),
        json={"content": "my password is hunter2"},
    )
    cursor = client.get(
        "/api/v1/memory-proposals",
        headers=bearer(owner_token),
        params={"before": "bad!"},
    )
    unauthenticated = client.get("/api/v1/memories")

    assert foreign.status_code == 404
    assert sensitive.status_code == 422
    assert sensitive.json() == {"detail": "sensitive_memory_content"}
    assert cursor.status_code == 422
    assert cursor.json() == {"detail": "invalid_cursor"}
    assert unauthenticated.status_code == 401


def test_approve_revalidates_legacy_sensitive_and_expired_pending_rows(
    product_client,
) -> None:
    client, factory = product_client
    token, user_id = register(client, "legacy-owner@example.com")
    sensitive = seed_proposal(factory, user_id, content="I take sertraline daily")
    expired = seed_proposal(
        factory,
        user_id,
        content="follow up about tomorrow",
        follow_up_at=datetime.now(UTC) - timedelta(minutes=1),
    )

    sensitive_response = client.post(
        f"/api/v1/memory-proposals/{sensitive.id}/approve",
        headers=bearer(token),
    )
    expired_response = client.post(
        f"/api/v1/memory-proposals/{expired.id}/approve",
        headers=bearer(token),
    )

    assert sensitive_response.status_code == 422
    assert sensitive_response.json() == {"detail": "sensitive_memory_content"}
    assert expired_response.status_code == 422
    assert expired_response.json() == {"detail": "invalid_follow_up_at"}
    with factory() as session:
        statuses = dict(
            session.execute(
                select(MemoryProposal.id, MemoryProposal.status).where(
                    MemoryProposal.id.in_([sensitive.id, expired.id])
                )
            ).all()
        )
        memory_count = session.scalar(
            select(func.count()).select_from(CompanionMemory)
        )
    assert statuses == {sensitive.id: "pending", expired.id: "pending"}
    assert memory_count == 0
