from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base, UTCDateTime, utc_now
from app.db.models import AuthSession, Conversation, Message, User
from app.db.session import create_engine_from_url, create_session_factory


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def session(tmp_path: Path):
    engine = create_engine_from_url(sqlite_url(tmp_path / "models.db"))
    Base.metadata.create_all(engine)
    with Session(engine) as database_session:
        yield database_session
    engine.dispose()


def make_user(session: Session, email: str = "user@example.com") -> User:
    user = User(email_normalized=email, password_hash="password-hash")
    session.add(user)
    session.commit()
    return user


def test_user_email_is_unique(session: Session) -> None:
    make_user(session)
    session.add(User(email_normalized="user@example.com", password_hash="another-hash"))

    with pytest.raises(IntegrityError):
        session.commit()


def test_model_ids_are_uuid_strings(session: Session) -> None:
    user = make_user(session)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash="token-hash",
        expires_at=utc_now() + timedelta(hours=1),
    )
    conversation = Conversation(user_id=user.id, companion_id="companion_001")
    session.add_all([auth_session, conversation])
    session.flush()
    message = Message(
        conversation_id=conversation.id,
        role="user",
        content="hello",
    )
    session.add(message)
    session.commit()

    for value in (user.id, auth_session.id, conversation.id, message.id):
        assert isinstance(value, str)
        assert str(UUID(value)) == value


def test_sqlite_foreign_keys_are_enabled_and_enforced(session: Session) -> None:
    assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    session.add(
        AuthSession(
            user_id="00000000-0000-0000-0000-000000000000",
            token_hash="orphan-token",
            expires_at=utc_now() + timedelta(hours=1),
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()


def test_foreign_keys_exist_in_model_metadata() -> None:
    auth_session_fk = next(iter(AuthSession.__table__.c.user_id.foreign_keys))
    conversation_fk = next(iter(Conversation.__table__.c.user_id.foreign_keys))
    message_fk = next(iter(Message.__table__.c.conversation_id.foreign_keys))

    assert auth_session_fk.target_fullname == "users.id"
    assert conversation_fk.target_fullname == "users.id"
    assert message_fk.target_fullname == "conversations.id"


def test_conversation_defaults_to_active(session: Session) -> None:
    user = make_user(session)
    conversation = Conversation(user_id=user.id, companion_id="companion_001")
    session.add(conversation)
    session.commit()

    assert conversation.status == "active"


def test_database_rejects_two_active_conversations_for_same_owner_and_companion(
    session: Session,
) -> None:
    user = make_user(session)
    session.add(
        Conversation(user_id=user.id, companion_id="companion_001"),
    )
    session.commit()
    session.add(
        Conversation(user_id=user.id, companion_id="companion_001"),
    )

    with pytest.raises(IntegrityError):
        session.commit()


def test_archived_conversation_can_coexist_with_active_conversation(session: Session) -> None:
    user = make_user(session)
    session.add_all(
        [
            Conversation(user_id=user.id, companion_id="companion_001"),
            Conversation(
                user_id=user.id,
                companion_id="companion_001",
                status="archived",
            ),
        ]
    )

    session.commit()


@pytest.mark.parametrize(
    ("model", "field_names"),
    [
        (
            User,
            (
                "adult_confirmed_at",
                "ai_disclosure_acknowledged_at",
                "created_at",
                "deleted_at",
            ),
        ),
        (AuthSession, ("expires_at", "revoked_at", "created_at")),
        (
            Conversation,
            ("last_message_at", "created_at", "updated_at"),
        ),
        (Message, ("created_at",)),
    ],
)
def test_datetime_columns_declare_timezone_semantics(model, field_names: tuple[str, ...]) -> None:
    for field_name in field_names:
        column_type = getattr(model.__table__.c, field_name).type
        assert isinstance(column_type, UTCDateTime)
        assert column_type.impl.timezone is True


def test_utc_now_returns_an_aware_utc_datetime() -> None:
    value = utc_now()

    assert isinstance(value, datetime)
    assert value.tzinfo is timezone.utc
    assert value.utcoffset() == timedelta(0)


def test_sqlite_datetime_round_trip_preserves_utc_semantics(session: Session) -> None:
    user = make_user(session)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash="round-trip-token",
        expires_at=utc_now() + timedelta(hours=1),
    )
    session.add(auth_session)
    session.commit()
    auth_session_id = auth_session.id
    session.expunge_all()

    reloaded = session.get(AuthSession, auth_session_id)

    assert reloaded is not None
    for value in (reloaded.expires_at, reloaded.created_at):
        assert value.tzinfo is not None
        assert value.utcoffset() == timedelta(0)
    assert reloaded.expires_at > utc_now()


def test_sqlite_file_parent_directory_is_created_before_connecting(tmp_path: Path) -> None:
    database_path = tmp_path / "nested" / "database" / "app.db"

    engine = create_engine_from_url(sqlite_url(database_path))

    assert database_path.parent.is_dir()
    engine.dispose()


def test_memory_database_does_not_create_a_memory_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    engine = create_engine_from_url("sqlite:///:memory:")

    assert not (tmp_path / ":memory:").exists()
    engine.dispose()


def test_create_session_factory_binds_sessions_to_requested_database(tmp_path: Path) -> None:
    database_path = tmp_path / "factory.db"
    session_factory = create_session_factory(sqlite_url(database_path))

    with session_factory() as database_session:
        database_name = database_session.get_bind().url.database

    assert database_name == database_path.as_posix()
