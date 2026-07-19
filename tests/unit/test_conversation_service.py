from __future__ import annotations

import base64
import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.conversations.service import (
    ConversationError,
    ConversationNotFound,
    ConversationService,
    ConversationUnavailable,
)
from app.db.base import Base, utc_now
from app.db.models import Conversation, Message, User
from app.db.session import create_session_factory


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    factory = create_session_factory(sqlite_url(tmp_path / "conversations.db"))
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    try:
        yield factory
    finally:
        engine.dispose()


def make_user(
    session_factory: sessionmaker[Session],
    email: str,
) -> User:
    with session_factory.begin() as database_session:
        user = User(email_normalized=email, password_hash="password-hash")
        database_session.add(user)
    return user


def test_create_archives_only_previous_active_for_same_owner_and_companion(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    other_user = make_user(session_factory, "other@example.com")
    service = ConversationService(session_factory)
    old_same = service.create(owner.id, "companion-a")
    other_companion = service.create(owner.id, "companion-b")
    other_owner = service.create(other_user.id, "companion-a")

    created = service.create(owner.id, "companion-a")

    with session_factory() as database_session:
        conversations = {
            item.id: item
            for item in database_session.scalars(select(Conversation)).all()
        }
    assert conversations[old_same.id].status == "archived"
    assert conversations[created.id].status == "active"
    assert conversations[other_companion.id].status == "active"
    assert conversations[other_owner.id].status == "active"
    assert conversations[old_same.id].updated_at <= conversations[created.id].updated_at


def test_get_current_is_scoped_to_owner_and_companion(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    other_user = make_user(session_factory, "other@example.com")
    service = ConversationService(session_factory)
    created = service.create(owner.id, "companion-a")

    assert service.get_current(owner.id, "companion-a").id == created.id
    assert service.get_current(other_user.id, "companion-a") is None
    assert service.get_current(owner.id, "companion-b") is None


def test_list_messages_rejects_foreign_conversation_without_reading_content(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    other_user = make_user(session_factory, "other@example.com")
    service = ConversationService(session_factory)
    conversation = service.create(owner.id, "companion-a")
    with session_factory.begin() as database_session:
        database_session.add(
            Message(
                conversation_id=conversation.id,
                role="user",
                content="owner secret",
            )
        )

    engine = session_factory.kw["bind"]
    executed: list[tuple[str, object]] = []

    def capture_sql(
        _connection,
        _cursor,
        statement,
        parameters,
        _context,
        _executemany,
    ) -> None:
        executed.append((statement, parameters))

    event.listen(engine, "before_cursor_execute", capture_sql)
    try:
        with pytest.raises(ConversationNotFound, match="Conversation not found"):
            service.list_messages(other_user.id, conversation.id)
    finally:
        event.remove(engine, "before_cursor_execute", capture_sql)

    assert len(executed) == 1
    statement, parameters = executed[0]
    normalized_sql = " ".join(statement.lower().split())
    assert "from conversations" in normalized_sql
    assert "conversations.id =" in normalized_sql
    assert "conversations.user_id =" in normalized_sql
    assert "from messages" not in normalized_sql
    assert "join messages" not in normalized_sql
    assert conversation.id in parameters
    assert other_user.id in parameters

    with pytest.raises(ConversationNotFound, match="Conversation not found"):
        service.list_messages(owner.id, "00000000-0000-0000-0000-000000000000")


def test_list_messages_allows_owned_empty_and_returns_stable_order(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    service = ConversationService(session_factory)
    empty = service.create(owner.id, "empty")
    populated = service.create(owner.id, "populated")
    same_time = utc_now()
    with session_factory.begin() as database_session:
        database_session.add_all(
            [
                Message(
                    id="00000000-0000-0000-0000-000000000002",
                    conversation_id=populated.id,
                    role="assistant",
                    content="second",
                    created_at=same_time,
                ),
                Message(
                    id="00000000-0000-0000-0000-000000000001",
                    conversation_id=populated.id,
                    role="user",
                    content="first",
                    created_at=same_time,
                ),
                Message(
                    id="00000000-0000-0000-0000-000000000003",
                    conversation_id=populated.id,
                    role="assistant",
                    content="later",
                    created_at=same_time + timedelta(seconds=1),
                ),
            ]
        )

    empty_page = service.list_messages(owner.id, empty.id)
    assert empty_page.items == []
    assert empty_page.next_cursor is None

    page = service.list_messages(owner.id, populated.id)
    assert [message.content for message in page.items] == [
        "first",
        "second",
        "later",
    ]
    assert page.next_cursor is None


def test_list_messages_pages_backwards_without_duplicates_or_omissions(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    service = ConversationService(session_factory)
    conversation = service.create(owner.id, "companion-a")
    created_at = utc_now()
    expected_ids = [
        f"00000000-0000-0000-0000-{index:012d}" for index in range(1, 7)
    ]
    with session_factory.begin() as database_session:
        database_session.add_all(
            [
                Message(
                    id=message_id,
                    conversation_id=conversation.id,
                    role="user",
                    content=message_id,
                    created_at=created_at,
                )
                for message_id in expected_ids
            ]
        )

    newest = service.list_messages(owner.id, conversation.id, limit=2)
    middle = service.list_messages(
        owner.id,
        conversation.id,
        limit=2,
        before=newest.next_cursor,
    )
    oldest = service.list_messages(
        owner.id,
        conversation.id,
        limit=2,
        before=middle.next_cursor,
    )

    assert [message.id for message in newest.items] == expected_ids[4:]
    assert [message.id for message in middle.items] == expected_ids[2:4]
    assert [message.id for message in oldest.items] == expected_ids[:2]
    assert newest.next_cursor is not None
    assert middle.next_cursor is not None
    assert oldest.next_cursor is None
    combined = oldest.items + middle.items + newest.items
    assert [message.id for message in combined] == expected_ids


def encode_cursor(payload: object) -> str:
    encoded = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(encoded).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "not-base64!",
        (
            "eyJ2IjoxLCJjcmVhdGVkX2F0IjoiMjAyNi0wNy0xOVQxMDowMDowMCswMDowMCIs"
            "ImlkIjoi4KC+In0"
        ),
        encode_cursor([]),
        encode_cursor(
            {
                "v": 2,
                "created_at": "2026-07-19T10:00:00+00:00",
                "id": "message-id",
            }
        ),
        encode_cursor(
            {
                "v": 1,
                "created_at": "2026-07-19T10:00:00",
                "id": "message-id",
            }
        ),
        encode_cursor(
            {
                "v": 1,
                "created_at": "2026-07-19T10:00:00+00:00",
                "id": "",
            }
        ),
        encode_cursor(
            {
                "v": 1,
                "created_at": "2026-07-19T10:00:00+00:00",
                "id": "message-id",
                "extra": True,
            }
        ),
    ],
)
def test_list_messages_rejects_malformed_or_structurally_invalid_cursor(
    session_factory: sessionmaker[Session],
    cursor: str,
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    service = ConversationService(session_factory)
    conversation = service.create(owner.id, "companion-a")

    with pytest.raises(ConversationError, match="invalid_cursor"):
        service.list_messages(owner.id, conversation.id, before=cursor)


def test_create_for_missing_user_uses_stable_public_error(
    session_factory: sessionmaker[Session],
) -> None:
    service = ConversationService(session_factory)

    with pytest.raises(
        ConversationUnavailable,
        match="Conversation could not be created",
    ) as error:
        service.create("00000000-0000-0000-0000-000000000000", "companion-a")

    assert "sql" not in str(error.value).lower()


def test_create_integrity_error_rolls_back_archiving_and_hides_internal_error(
    session_factory: sessionmaker[Session],
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    service = ConversationService(session_factory)
    old_active = service.create(owner.id, "companion-a")
    engine = session_factory.kw["bind"]

    def force_conversation_insert_failure(
        _connection,
        _cursor,
        statement,
        parameters,
        _context,
        _executemany,
    ) -> None:
        normalized_sql = " ".join(statement.lower().split())
        if normalized_sql.startswith("insert into conversations"):
            raise IntegrityError(
                statement,
                parameters,
                RuntimeError("forced internal detail"),
            )

    event.listen(engine, "before_cursor_execute", force_conversation_insert_failure)
    try:
        with pytest.raises(ConversationUnavailable) as error:
            service.create(owner.id, "companion-a")
    finally:
        event.remove(
            engine,
            "before_cursor_execute",
            force_conversation_insert_failure,
        )

    assert str(error.value) == "Conversation could not be created."
    assert "sql" not in str(error.value).lower()
    assert "forced" not in str(error.value).lower()
    with session_factory() as database_session:
        stored = database_session.get(Conversation, old_active.id)
        conversation_count = database_session.scalar(
            select(func.count()).select_from(Conversation)
        )
    assert stored is not None
    assert stored.status == "active"
    assert conversation_count == 1
