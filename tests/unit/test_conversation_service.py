from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.conversations.service import (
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

    with pytest.raises(ConversationNotFound, match="Conversation not found"):
        service.list_messages(other_user.id, conversation.id)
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

    assert service.list_messages(owner.id, empty.id) == []
    messages = service.list_messages(owner.id, populated.id)
    assert [message.content for message in messages] == ["first", "second", "later"]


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
