from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.auth.passwords import verify_password
from app.auth.tokens import hash_session_token
from app.core.config import Settings
from app.db.base import Base, utc_now
from app.db.models import AuthSession, User
from app.db.session import create_session_factory
from app.main import create_app


PASSWORD = "correct horse battery staple"


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def product_client(tmp_path: Path):
    session_factory = create_session_factory(sqlite_url(tmp_path / "product-auth.db"))
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(engine)
    app = create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=Settings(),
        session_factory=session_factory,
    )
    with TestClient(app) as client:
        yield client, session_factory, app
    engine.dispose()


def registration_payload(**overrides) -> dict[str, object]:
    payload: dict[str, object] = {
        "email": " User@Example.COM ",
        "password": PASSWORD,
        "adult_confirmed": True,
        "terms_version": " terms-v1 ",
        "privacy_version": " privacy-v1 ",
    }
    payload.update(overrides)
    return payload


def register(client: TestClient, **overrides):
    return client.post("/api/v1/auth/register", json=registration_payload(**overrides))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_returns_minimal_user_and_stores_only_hashes(product_client) -> None:
    client, session_factory, _ = product_client

    response = register(client)

    assert response.status_code == 201
    payload = response.json()
    assert set(payload) == {"access_token", "token_type", "user"}
    assert payload["token_type"] == "bearer"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert payload["user"] == {
        "id": payload["user"]["id"],
        "email": "user@example.com",
        "companion_name": None,
        "support_preference": None,
        "onboarding_complete": False,
    }
    with session_factory() as database_session:
        stored_user = database_session.execute(select(User)).scalar_one()
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
    assert stored_user.password_hash != PASSWORD
    assert verify_password(PASSWORD, stored_user.password_hash)
    assert stored_session.token_hash == hash_session_token(payload["access_token"])
    assert stored_session.token_hash != payload["access_token"]
    assert stored_user.terms_version == "terms-v1"
    assert stored_user.privacy_version == "privacy-v1"


@pytest.mark.parametrize(
    "payload",
    [
        {
            "email": "user@example.com",
            "password": PASSWORD,
            "terms_version": "terms-v1",
            "privacy_version": "privacy-v1",
        },
        registration_payload(adult_confirmed=False),
        registration_payload(adult_confirmed="true"),
        registration_payload(email="not-an-email"),
        registration_payload(email="a @example.com"),
        registration_payload(password="too-short"),
        registration_payload(terms_version=" "),
        registration_payload(privacy_version=" "),
        registration_payload(extra_field="not-allowed"),
    ],
)
def test_register_validation_and_gates_return_public_400(
    product_client,
    payload: dict[str, object],
) -> None:
    client, _, _ = product_client

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 400
    assert set(response.json()) == {"detail"}
    assert "password_hash" not in response.text
    assert "sql" not in response.text.lower()


def test_register_rejects_duplicates_and_invalid_invites_with_400(tmp_path: Path) -> None:
    session_factory = create_session_factory(sqlite_url(tmp_path / "invite.db"))
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(engine)
    app = create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=Settings(registration_invite_code="pilot-only"),
        session_factory=session_factory,
    )
    try:
        with TestClient(app) as client:
            rejected = register(client, invite_code="wrong")
            created = register(client, invite_code="pilot-only")
            duplicate = register(client, email="USER@example.com", invite_code="pilot-only")
    finally:
        engine.dispose()

    assert rejected.status_code == 400
    assert created.status_code == 201
    assert duplicate.status_code == 400
    assert duplicate.json() == {"detail": "Registration could not be completed."}


def test_login_has_minimal_response_and_uniform_401_failure(product_client) -> None:
    client, _, _ = product_client
    created = register(client).json()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": " USER@example.com ", "password": PASSWORD},
    )
    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "wrong password"},
    )
    missing = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "wrong password"},
    )
    malformed = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "extra_field": "not-allowed"},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.json()["access_token"] != created["access_token"]
    assert response.json()["user"] == created["user"]
    assert wrong.status_code == missing.status_code == malformed.status_code == 401
    assert wrong.json() == missing.json() == malformed.json() == {
        "detail": "Invalid email or password."
    }


def test_bearer_header_is_the_only_authentication_source(product_client) -> None:
    client, _, _ = product_client
    token = register(client).json()["access_token"]

    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/me", params={"access_token": token}).status_code == 401
    client.cookies.set("access_token", token)
    assert client.get("/api/v1/me").status_code == 401
    client.cookies.clear()
    assert client.get("/api/v1/me", headers={"Authorization": token}).status_code == 401
    assert (
        client.get("/api/v1/me", headers={"Authorization": f"Basic {token}"}).status_code
        == 401
    )
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer"}).status_code == 401
    accepted = client.get("/api/v1/me", headers=bearer(token))
    assert accepted.status_code == 200
    assert accepted.json()["email"] == "user@example.com"


def test_unknown_expired_and_revoked_tokens_return_bearer_401(product_client) -> None:
    client, session_factory, _ = product_client
    token = register(client).json()["access_token"]
    unknown = client.get("/api/v1/me", headers=bearer("unknown-token"))

    with session_factory.begin() as database_session:
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
        stored_session.expires_at = utc_now() - timedelta(seconds=1)
    expired = client.get("/api/v1/me", headers=bearer(token))

    token = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
    ).json()["access_token"]
    logged_out = client.post("/api/v1/auth/logout", headers=bearer(token))
    revoked = client.get("/api/v1/me", headers=bearer(token))

    for response in (unknown, expired, revoked):
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    assert logged_out.status_code == 204
    assert logged_out.content == b""


def test_unknown_token_cannot_use_logout(product_client) -> None:
    client, _, _ = product_client

    response = client.post(
        "/api/v1/auth/logout",
        headers=bearer("unknown-token"),
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_create_app_uses_injected_session_factory_and_preserves_old_422(
    product_client,
) -> None:
    client, session_factory, app = product_client

    assert app.state.session_factory is session_factory
    assert app.state.settings == Settings()
    old_response = client.post("/api/chat", json={})

    assert old_response.status_code == 422


def test_create_app_builds_factory_from_settings_without_creating_tables(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "unmigrated.db"
    settings = Settings(database_url=sqlite_url(database_path))

    app = create_app(
        orchestrator=object(),
        character_manager=object(),
        settings=settings,
    )
    engine = app.state.session_factory.kw["bind"]
    try:
        assert app.state.settings is settings
        assert engine.url.database == database_path.as_posix()
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_registration_openapi_requires_non_nullable_adult_confirmation(
    product_client,
) -> None:
    _, _, app = product_client

    schema = app.openapi()["components"]["schemas"]["RegisterRequest"]

    assert "adult_confirmed" in schema["required"]
    assert schema["properties"]["adult_confirmed"]["type"] == "boolean"
    assert "anyOf" not in schema["properties"]["adult_confirmed"]
    assert schema["properties"]["email"]["minLength"] == 3
    assert schema["properties"]["email"]["maxLength"] == 254
    assert schema["properties"]["terms_version"]["minLength"] == 1
    assert schema["properties"]["terms_version"]["maxLength"] == 64
    assert schema["properties"]["privacy_version"]["minLength"] == 1
    assert schema["properties"]["privacy_version"]["maxLength"] == 64
