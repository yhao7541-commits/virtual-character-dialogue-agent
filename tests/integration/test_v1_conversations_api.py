from __future__ import annotations

import base64
import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.base import Base, utc_now
from app.db.models import Conversation, Message
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def product_client(tmp_path: Path):
    session_factory = create_session_factory(
        sqlite_url(tmp_path / "product-conversations.db")
    )
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(engine)
    app = create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=Settings(),
        session_factory=session_factory,
    )
    with TestClient(app) as client:
        yield client, session_factory
    engine.dispose()


def register(client: TestClient, email: str) -> tuple[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "adult_confirmed": True,
            "terms_version": "terms-v1",
            "privacy_version": "privacy-v1",
        },
    )
    assert response.status_code == 201
    payload = response.json()
    return payload["access_token"], payload["user"]["id"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def encode_cursor(payload: object) -> str:
    encoded = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(encoded).decode().rstrip("=")


def create_conversation(
    client: TestClient,
    token: str,
    companion_id: str = "character_001",
):
    return client.post(
        "/api/v1/conversations",
        headers=bearer(token),
        json={"companion_id": companion_id},
    )


def test_create_current_refresh_and_archive_flow(product_client) -> None:
    client, session_factory = product_client
    token, _ = register(client, "owner@example.com")

    missing = client.get(
        "/api/v1/conversations/current",
        headers=bearer(token),
        params={"companion_id": "character_001"},
    )
    first = create_conversation(client, token)
    refreshed = client.get(
        "/api/v1/conversations/current",
        headers=bearer(token),
        params={"companion_id": "character_001"},
    )
    second = create_conversation(client, token)

    assert missing.status_code == 404
    assert first.status_code == 201
    assert refreshed.status_code == 200
    assert refreshed.json()["id"] == first.json()["id"]
    assert second.status_code == 201
    assert second.json()["id"] != first.json()["id"]
    assert set(second.json()) == {
        "id",
        "companion_id",
        "status",
        "last_message_at",
        "created_at",
        "updated_at",
    }
    assert "user_id" not in second.json()
    with session_factory() as database_session:
        stored = {
            item.id: item
            for item in database_session.scalars(select(Conversation)).all()
        }
    assert stored[first.json()["id"]].status == "archived"
    assert stored[second.json()["id"]].status == "active"


def test_accounts_cannot_read_each_others_current_or_messages(product_client) -> None:
    client, session_factory = product_client
    owner_token, _ = register(client, "owner@example.com")
    stranger_token, _ = register(client, "stranger@example.com")
    created = create_conversation(client, owner_token).json()
    with session_factory.begin() as database_session:
        database_session.add(
            Message(
                conversation_id=created["id"],
                role="assistant",
                content="private content",
                provider="private-provider",
                model="private-model",
                input_tokens=17,
                output_tokens=23,
                latency_ms=99,
            )
        )

    foreign_current = client.get(
        "/api/v1/conversations/current",
        headers=bearer(stranger_token),
        params={"companion_id": "character_001"},
    )
    foreign_messages = client.get(
        f"/api/v1/conversations/{created['id']}/messages",
        headers=bearer(stranger_token),
    )
    unknown_messages = client.get(
        "/api/v1/conversations/00000000-0000-0000-0000-000000000000/messages",
        headers=bearer(stranger_token),
    )
    owner_messages = client.get(
        f"/api/v1/conversations/{created['id']}/messages",
        headers=bearer(owner_token),
    )

    assert foreign_current.status_code == 404
    assert foreign_messages.status_code == 404
    assert unknown_messages.status_code == 404
    assert foreign_messages.json() == unknown_messages.json()
    assert "private content" not in foreign_messages.text
    assert owner_messages.status_code == 200
    assert owner_messages.json()["next_cursor"] is None
    assert len(owner_messages.json()["items"]) == 1
    message = owner_messages.json()["items"][0]
    assert set(message) == {
        "id",
        "conversation_id",
        "role",
        "content",
        "support_mode",
        "risk_level",
        "response_source",
        "created_at",
    }
    for hidden in (
        "user_id",
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "latency_ms",
    ):
        assert hidden not in message


def test_owned_empty_messages_and_unknown_conversation(product_client) -> None:
    client, _ = product_client
    token, _ = register(client, "owner@example.com")
    conversation_id = create_conversation(client, token).json()["id"]

    empty = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
    )
    unknown = client.get(
        "/api/v1/conversations/00000000-0000-0000-0000-000000000000/messages",
        headers=bearer(token),
    )

    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None}
    assert unknown.status_code == 404


def test_messages_hide_owned_non_product_companion_conversation(
    product_client,
) -> None:
    client, session_factory = product_client
    token, user_id = register(client, "legacy-owner@example.com")
    with session_factory.begin() as database_session:
        conversation = Conversation(
            user_id=user_id,
            companion_id="internal-character",
        )
        database_session.add(conversation)
        database_session.flush()
        database_session.add(
            Message(
                conversation_id=conversation.id,
                role="assistant",
                content="internal-only message",
            )
        )
        conversation_id = conversation.id

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
    )
    unknown = client.get(
        "/api/v1/conversations/00000000-0000-0000-0000-000000000000/messages",
        headers=bearer(token),
    )

    assert response.status_code == 404
    assert response.json() == unknown.json()
    assert "internal-only message" not in response.text


def test_messages_default_to_latest_fifty_and_page_to_older_items(
    product_client,
) -> None:
    client, session_factory = product_client
    token, _ = register(client, "owner@example.com")
    conversation_id = create_conversation(client, token).json()["id"]
    created_at = utc_now()
    expected_ids = [
        f"00000000-0000-0000-0000-{index:012d}" for index in range(1, 54)
    ]
    with session_factory.begin() as database_session:
        database_session.add_all(
            [
                Message(
                    id=message_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=message_id,
                    created_at=created_at + timedelta(seconds=index // 3),
                )
                for index, message_id in enumerate(expected_ids)
            ]
        )

    default_page = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
    )
    first_page = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
        params={"limit": 50},
    )
    second_page = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
        params={
            "limit": 50,
            "before": first_page.json()["next_cursor"],
        },
    )

    assert default_page.status_code == first_page.status_code == 200
    assert default_page.json() == first_page.json()
    first_payload = first_page.json()
    second_payload = second_page.json()
    first_ids = [item["id"] for item in first_payload["items"]]
    second_ids = [item["id"] for item in second_payload["items"]]
    assert first_ids == expected_ids[3:]
    assert second_ids == expected_ids[:3]
    assert first_payload["next_cursor"]
    assert second_payload["next_cursor"] is None
    assert len(first_ids) == 50
    assert len(set(first_ids + second_ids)) == 53
    assert second_ids + first_ids == expected_ids


@pytest.mark.parametrize("limit", [0, 101])
def test_messages_reject_limit_outside_one_to_one_hundred(
    product_client,
    limit: int,
) -> None:
    client, _ = product_client
    token, _ = register(client, f"limit-{limit}@example.com")
    conversation_id = create_conversation(client, token).json()["id"]

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
        params={"limit": limit},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "cursor",
    [
        "not-base64!",
        encode_cursor([]),
        encode_cursor(
            {
                "v": 1,
                "created_at": "2026-07-19T10:00:00",
                "id": "message-id",
            }
        ),
    ],
)
def test_messages_reject_invalid_cursor_with_stable_detail(
    product_client,
    cursor: str,
) -> None:
    client, _ = product_client
    token, _ = register(client, "cursor@example.com")
    conversation_id = create_conversation(client, token).json()["id"]

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=bearer(token),
        params={"before": cursor},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "invalid_cursor"}


def test_create_rejects_forged_owner_and_invalid_companion_ids(product_client) -> None:
    client, session_factory = product_client
    token, user_id = register(client, "owner@example.com")

    forged = client.post(
        "/api/v1/conversations",
        headers=bearer(token),
        json={"companion_id": "character_001", "user_id": "forged-user"},
    )
    blank = create_conversation(client, token, "   ")
    oversized = create_conversation(client, token, "x" * 129)

    assert forged.status_code == blank.status_code == oversized.status_code == 422
    with session_factory() as database_session:
        assert database_session.scalars(select(Conversation)).all() == []

    created = create_conversation(client, token)
    assert created.status_code == 201
    with session_factory() as database_session:
        stored = database_session.execute(select(Conversation)).scalar_one()
    assert stored.user_id == user_id


@pytest.mark.parametrize("companion_id", ["   ", "x" * 129])
def test_current_rejects_invalid_companion_ids(
    product_client,
    companion_id: str,
) -> None:
    client, _ = product_client
    token, _ = register(client, f"{len(companion_id)}@example.com")

    response = client.get(
        "/api/v1/conversations/current",
        headers=bearer(token),
        params={"companion_id": companion_id},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("method", ["create", "current"])
def test_product_conversations_reject_non_product_companion_id(
    product_client,
    method: str,
) -> None:
    client, _ = product_client
    token, _ = register(client, f"fixed-{method}@example.com")

    if method == "create":
        response = create_conversation(client, token, "companion-a")
    else:
        response = client.get(
            "/api/v1/conversations/current",
            headers=bearer(token),
            params={"companion_id": "companion-a"},
        )

    assert response.status_code == 422
    assert response.json() == {"detail": "invalid_companion_id"}


def test_conversation_endpoints_require_bearer_authentication(product_client) -> None:
    client, _ = product_client

    responses = [
        client.get(
            "/api/v1/conversations/current",
            params={"companion_id": "character_001"},
        ),
        client.post(
            "/api/v1/conversations",
            json={"companion_id": "character_001"},
        ),
        client.get(
            "/api/v1/conversations/00000000-0000-0000-0000-000000000000/messages"
        ),
    ]

    assert {response.status_code for response in responses} == {401}
    assert all(
        response.headers["www-authenticate"] == "Bearer" for response in responses
    )
