from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.base import Base
from app.db.models import AuthSession, User
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def product_client(tmp_path: Path):
    session_factory = create_session_factory(sqlite_url(tmp_path / "product-account.db"))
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


def register(client: TestClient, email: str = "user@example.com") -> dict[str, object]:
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
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_returns_null_companion_name(product_client) -> None:
    client, _ = product_client

    registered = register(client)

    assert registered["user"]["companion_name"] is None


def test_onboarding_requires_explicit_disclosure_and_completes_user(
    product_client,
) -> None:
    client, _ = product_client
    registered = register(client)
    token = registered["access_token"]

    before = client.get("/api/v1/me", headers=bearer(token))
    rejected = client.post(
        "/api/v1/onboarding",
        headers=bearer(token),
        json={
            "companion_name": "晚星",
            "support_preference": "listen",
            "ai_disclosure_acknowledged": False,
        },
    )
    completed = client.post(
        "/api/v1/onboarding",
        headers=bearer(token),
        json={
            "companion_name": "  Ｌｕｎａ１２  ",
            "support_preference": "comfort",
            "ai_disclosure_acknowledged": True,
        },
    )

    assert before.status_code == 200
    assert before.json()["onboarding_complete"] is False
    assert rejected.status_code == 400
    assert completed.status_code == 200
    assert completed.json()["companion_name"] == "Luna12"
    assert completed.json()["support_preference"] == "comfort"
    assert completed.json()["onboarding_complete"] is True


@pytest.mark.parametrize("support_preference", ["listen", "comfort", "problem_solve"])
def test_onboarding_accepts_only_supported_preferences(
    product_client,
    support_preference: str,
) -> None:
    client, _ = product_client
    token = register(client, f"{support_preference}@example.com")["access_token"]

    response = client.post(
        "/api/v1/onboarding",
        headers=bearer(token),
        json={
            "companion_name": "晚星",
            "support_preference": support_preference,
            "ai_disclosure_acknowledged": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["support_preference"] == support_preference


def test_onboarding_rejects_invalid_name_without_partial_update(product_client) -> None:
    client, session_factory = product_client
    token = register(client)["access_token"]

    response = client.post(
        "/api/v1/onboarding",
        headers=bearer(token),
        json={
            "companion_name": "   ",
            "support_preference": "comfort",
            "ai_disclosure_acknowledged": True,
        },
    )

    assert response.status_code == 422
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
    assert stored_user.companion_name is None
    assert stored_user.support_preference is None
    assert stored_user.ai_disclosure_acknowledged_at is None


def test_user_is_not_onboarded_without_companion_name(product_client) -> None:
    client, session_factory = product_client
    registered = register(client)
    token = registered["access_token"]
    user_id = registered["user"]["id"]
    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, user_id)
        assert stored_user is not None
        stored_user.support_preference = "listen"
        stored_user.ai_disclosure_acknowledged_at = stored_user.created_at

    response = client.get("/api/v1/me", headers=bearer(token))

    assert response.status_code == 200
    assert response.json()["companion_name"] is None
    assert response.json()["onboarding_complete"] is False


def test_companion_profile_update_is_owner_scoped_and_preserves_onboarding(
    product_client,
) -> None:
    client, session_factory = product_client
    first = register(client, "first@example.com")
    second = register(client, "second@example.com")
    first_token = first["access_token"]
    second_token = second["access_token"]
    for token, companion_name, preference in (
        (first_token, "晚星", "comfort"),
        (second_token, "月见", "listen"),
    ):
        response = client.post(
            "/api/v1/onboarding",
            headers=bearer(token),
            json={
                "companion_name": companion_name,
                "support_preference": preference,
                "ai_disclosure_acknowledged": True,
            },
        )
        assert response.status_code == 200

    updated = client.patch(
        "/api/v1/me/companion-profile",
        headers=bearer(first_token),
        json={"companion_name": "  Ｌｕｎａ１２  "},
    )

    assert updated.status_code == 200
    assert updated.json()["companion_name"] == "Luna12"
    assert updated.json()["support_preference"] == "comfort"
    assert updated.json()["onboarding_complete"] is True
    assert client.get("/api/v1/me", headers=bearer(second_token)).json()[
        "companion_name"
    ] == "月见"
    with session_factory() as database_session:
        stored_first = database_session.get(User, first["user"]["id"])
        assert stored_first is not None
        assert stored_first.support_preference == "comfort"
        assert stored_first.ai_disclosure_acknowledged_at is not None


def test_companion_profile_rejects_invalid_and_extra_fields(product_client) -> None:
    client, _ = product_client
    registered = register(client)
    token = registered["access_token"]

    invalid = client.patch(
        "/api/v1/me/companion-profile",
        headers=bearer(token),
        json={"companion_name": "   "},
    )
    extra = client.patch(
        "/api/v1/me/companion-profile",
        headers=bearer(token),
        json={"companion_name": "晚星", "user_id": registered["user"]["id"]},
    )

    assert invalid.status_code == extra.status_code == 422


def test_preferences_update_does_not_forge_ai_disclosure(product_client) -> None:
    client, session_factory = product_client
    token = register(client)["access_token"]

    updated = client.patch(
        "/api/v1/me/preferences",
        headers=bearer(token),
        json={"support_preference": "problem_solve"},
    )

    assert updated.status_code == 200
    assert updated.json()["support_preference"] == "problem_solve"
    assert updated.json()["onboarding_complete"] is False
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
    assert stored_user.ai_disclosure_acknowledged_at is None


def test_preferences_reject_extra_or_invalid_fields(product_client) -> None:
    client, _ = product_client
    token = register(client)["access_token"]

    extra = client.patch(
        "/api/v1/me/preferences",
        headers=bearer(token),
        json={"support_preference": "listen", "ai_disclosure_acknowledged": True},
    )
    invalid = client.patch(
        "/api/v1/me/preferences",
        headers=bearer(token),
        json={"support_preference": "give_advice"},
    )

    assert extra.status_code == 422
    assert invalid.status_code == 422


@pytest.mark.parametrize("body", [None, {}, {"current_password": "wrong password"}])
def test_failed_account_deletion_returns_400_and_keeps_session_valid(
    product_client,
    body: dict[str, str] | None,
) -> None:
    client, session_factory = product_client
    token = register(client)["access_token"]

    response = client.request(
        "DELETE",
        "/api/v1/me",
        headers=bearer(token),
        json=body,
    )

    assert response.status_code == 400
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 200
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
    assert stored_user.deleted_at is None
    assert stored_session.revoked_at is None


def test_oversized_deletion_password_is_rejected_without_changing_account(
    product_client,
) -> None:
    client, session_factory = product_client
    token = register(client)["access_token"]

    response = client.request(
        "DELETE",
        "/api/v1/me",
        headers=bearer(token),
        json={"current_password": "x" * 129},
    )

    assert response.status_code == 422
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 200
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
    assert stored_user.deleted_at is None
    assert stored_session.revoked_at is None


def test_successful_account_deletion_revokes_all_sessions(product_client) -> None:
    client, session_factory = product_client
    first_token = register(client)["access_token"]
    second_token = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
    ).json()["access_token"]

    response = client.request(
        "DELETE",
        "/api/v1/me",
        headers=bearer(first_token),
        json={"current_password": PASSWORD},
    )

    assert response.status_code == 204
    assert response.content == b""
    assert client.get("/api/v1/me", headers=bearer(first_token)).status_code == 401
    assert client.get("/api/v1/me", headers=bearer(second_token)).status_code == 401
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
        sessions = database_session.scalars(select(AuthSession)).all()
    assert stored_user.deleted_at is not None
    assert all(item.revoked_at is not None for item in sessions)


def test_account_endpoints_require_bearer_authentication(product_client) -> None:
    client, _ = product_client

    responses = [
        client.get("/api/v1/me"),
        client.post(
            "/api/v1/onboarding",
            json={
                "companion_name": "晚星",
                "support_preference": "listen",
                "ai_disclosure_acknowledged": True,
            },
        ),
        client.patch(
            "/api/v1/me/preferences",
            json={"support_preference": "listen"},
        ),
        client.patch(
            "/api/v1/me/companion-profile",
            json={"companion_name": "晚星"},
        ),
        client.request(
            "DELETE",
            "/api/v1/me",
            json={"current_password": PASSWORD},
        ),
    ]

    assert {response.status_code for response in responses} == {401}
