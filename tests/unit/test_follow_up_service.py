from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Lock

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker

from app.companion.follow_up_service import (
    FollowUpNotFound,
    FollowUpResolved,
    FollowUpService,
    FollowUpUnavailable,
)
from app.db.base import Base
from app.db.models import CompanionMemory, Conversation, MemoryProposal, Message, User
from app.db.session import create_session_factory


NOW = datetime(2026, 7, 19, 12, tzinfo=UTC)


@pytest.fixture
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    factory = create_session_factory(
        f"sqlite:///{(tmp_path / 'follow-ups.db').as_posix()}"
    )
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    try:
        yield factory
    finally:
        engine.dispose()


def make_user(session_factory, email: str) -> User:
    with session_factory.begin() as session:
        user = User(email_normalized=email, password_hash="hash")
        session.add(user)
        session.flush()
    return user


def make_memory(
    session_factory,
    user: User,
    *,
    memory_id: str | None = None,
    companion_id: str = "character_001",
    follow_up_at: datetime | None = NOW - timedelta(minutes=1),
    follow_up_status: str = "pending",
    deleted_at: datetime | None = None,
) -> CompanionMemory:
    with session_factory.begin() as session:
        conversation = session.execute(
            select(Conversation).where(
                Conversation.user_id == user.id,
                Conversation.companion_id == companion_id,
            )
        ).scalar_one_or_none()
        if conversation is None:
            conversation = Conversation(
                user_id=user.id,
                companion_id=companion_id,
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
            user_id=user.id,
            companion_id=companion_id,
            source_message_id=message.id,
            kind="follow_up",
            content=f"follow up {memory_id or message.id}",
            reason_code="explicit_follow_up",
            follow_up_at=follow_up_at,
            status="approved",
        )
        session.add(proposal)
        session.flush()
        memory = CompanionMemory(
            id=memory_id,
            user_id=user.id,
            companion_id=companion_id,
            proposal_id=proposal.id,
            kind="follow_up",
            content=proposal.content,
            follow_up_at=follow_up_at,
            follow_up_status=follow_up_status,
            deleted_at=deleted_at,
        )
        session.add(memory)
        session.flush()
    return memory


def test_due_filters_orders_limits_and_does_not_change_state(session_factory) -> None:
    owner = make_user(session_factory, "owner@example.com")
    stranger = make_user(session_factory, "stranger@example.com")
    second = make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000002",
    )
    first = make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000001",
    )
    make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000003",
        follow_up_at=NOW + timedelta(minutes=1),
    )
    make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000004",
        follow_up_status="shown",
    )
    make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000005",
        deleted_at=NOW,
    )
    make_memory(
        session_factory,
        owner,
        memory_id="00000000-0000-0000-0000-000000000006",
        companion_id="other-character",
    )
    make_memory(
        session_factory,
        stranger,
        memory_id="00000000-0000-0000-0000-000000000007",
    )
    service = FollowUpService(session_factory, clock=lambda: NOW)

    page = service.due(owner.id, limit=2)

    assert [item.id for item in page.items] == [first.id, second.id]
    assert page.next_cursor is None
    with session_factory() as session:
        stored = session.get(CompanionMemory, first.id)
        assert stored.follow_up_status == "pending"
        assert stored.follow_up_shown_at is None


@pytest.mark.parametrize("limit", [0, 11])
def test_due_rejects_limits_outside_public_range(session_factory, limit: int) -> None:
    service = FollowUpService(session_factory, clock=lambda: NOW)

    with pytest.raises(ValueError, match="invalid_limit"):
        service.due("owner", limit=limit)


def test_show_marks_due_once_and_preserves_first_shown_time(session_factory) -> None:
    owner = make_user(session_factory, "owner@example.com")
    memory = make_memory(session_factory, owner)
    clock = [NOW]
    service = FollowUpService(session_factory, clock=lambda: clock[0])

    shown = service.show(owner.id, memory.id)
    clock[0] = NOW + timedelta(hours=1)
    repeated = service.show(owner.id, memory.id)

    assert shown.follow_up_status == "shown"
    assert shown.follow_up_shown_at == NOW
    assert repeated.follow_up_shown_at == NOW
    assert repeated.follow_up_resolved_at is None


def test_show_rejects_unavailable_resolved_and_foreign_memories(session_factory) -> None:
    owner = make_user(session_factory, "owner@example.com")
    stranger = make_user(session_factory, "stranger@example.com")
    future = make_memory(
        session_factory,
        owner,
        follow_up_at=NOW + timedelta(minutes=1),
    )
    dismissed = make_memory(
        session_factory,
        owner,
        follow_up_status="dismissed",
    )
    none = make_memory(
        session_factory,
        owner,
        follow_up_at=None,
        follow_up_status="none",
    )
    service = FollowUpService(session_factory, clock=lambda: NOW)

    with pytest.raises(FollowUpUnavailable, match="follow_up_unavailable"):
        service.show(owner.id, future.id)
    for item in (dismissed, none):
        with pytest.raises(FollowUpResolved, match="follow_up_resolved"):
            service.show(owner.id, item.id)
    with pytest.raises(FollowUpNotFound, match="follow_up_not_found"):
        service.show(stranger.id, future.id)


def test_dismiss_allows_future_pending_and_is_idempotent(session_factory) -> None:
    owner = make_user(session_factory, "owner@example.com")
    memory = make_memory(
        session_factory,
        owner,
        follow_up_at=NOW + timedelta(days=1),
    )
    clock = [NOW]
    service = FollowUpService(session_factory, clock=lambda: clock[0])

    dismissed = service.dismiss(owner.id, memory.id)
    clock[0] = NOW + timedelta(hours=1)
    repeated = service.dismiss(owner.id, memory.id)

    assert dismissed.follow_up_status == "dismissed"
    assert dismissed.follow_up_resolved_at == NOW
    assert repeated.follow_up_resolved_at == NOW


@pytest.mark.parametrize("status", ["completed", "none"])
def test_dismiss_rejects_resolved_states(
    session_factory,
    status: str,
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    memory = make_memory(
        session_factory,
        owner,
        follow_up_at=None if status == "none" else NOW,
        follow_up_status=status,
    )
    service = FollowUpService(session_factory, clock=lambda: NOW)

    with pytest.raises(FollowUpResolved, match="follow_up_resolved"):
        service.dismiss(owner.id, memory.id)


def competing_update_barrier(session_factory):
    barrier = Barrier(2)
    lock = Lock()
    synchronized = 0
    engine = session_factory.kw["bind"]

    def before_cursor_execute(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ):
        nonlocal synchronized
        normalized = " ".join(statement.lower().split())
        if (
            normalized.startswith("update companion_memories")
            and "follow_up_status" in normalized
        ):
            with lock:
                if synchronized >= 2:
                    return
                synchronized += 1
            barrier.wait(timeout=5)

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    return engine, before_cursor_execute


def test_concurrent_show_and_dismiss_converge_without_database_error(
    session_factory,
) -> None:
    owner = make_user(session_factory, "owner@example.com")
    memory = make_memory(session_factory, owner)
    engine, hook = competing_update_barrier(session_factory)
    service = FollowUpService(session_factory, clock=lambda: NOW)

    def capture(action):
        try:
            return action()
        except Exception as exc:
            return exc

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [
                future.result()
                for future in (
                    pool.submit(capture, lambda: service.show(owner.id, memory.id)),
                    pool.submit(capture, lambda: service.dismiss(owner.id, memory.id)),
                )
            ]
    finally:
        event.remove(engine, "before_cursor_execute", hook)

    show_result, dismiss_result = results
    assert isinstance(show_result, (CompanionMemory, FollowUpResolved))
    assert isinstance(dismiss_result, CompanionMemory)
    assert dismiss_result.follow_up_status == "dismissed"
    with session_factory() as session:
        stored = session.get(CompanionMemory, memory.id)
        assert stored.follow_up_status == "dismissed"
