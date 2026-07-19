from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.companion.constants import COMPANION_ID
from app.db.base import utc_now
from app.db.models import CompanionMemory


class FollowUpError(Exception):
    """Stable public follow-up service error."""


class FollowUpNotFound(FollowUpError):
    pass


class FollowUpResolved(FollowUpError):
    pass


class FollowUpUnavailable(FollowUpError):
    pass


@dataclass(frozen=True)
class FollowUpPage:
    items: list[CompanionMemory]
    next_cursor: None = None


class FollowUpService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock=utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def due(self, user_id: str, *, limit: int = 1) -> FollowUpPage:
        if not 1 <= limit <= 10:
            raise ValueError("invalid_limit")
        with self._session_factory() as session:
            items = list(
                session.scalars(
                    select(CompanionMemory)
                    .where(
                        CompanionMemory.user_id == user_id,
                        CompanionMemory.companion_id == COMPANION_ID,
                        CompanionMemory.deleted_at.is_(None),
                        CompanionMemory.follow_up_status == "pending",
                        CompanionMemory.follow_up_at <= self._clock(),
                    )
                    .order_by(
                        CompanionMemory.follow_up_at.asc(),
                        CompanionMemory.id.asc(),
                    )
                    .limit(limit)
                )
            )
        return FollowUpPage(items=items)

    def show(self, user_id: str, memory_id: str) -> CompanionMemory:
        now = self._clock()
        with self._session_factory.begin() as session:
            claimed = session.execute(
                update(CompanionMemory)
                .where(
                    CompanionMemory.id == memory_id,
                    CompanionMemory.user_id == user_id,
                    CompanionMemory.companion_id == COMPANION_ID,
                    CompanionMemory.deleted_at.is_(None),
                    CompanionMemory.follow_up_status == "pending",
                    CompanionMemory.follow_up_at <= now,
                )
                .values(
                    follow_up_status="shown",
                    follow_up_shown_at=now,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            memory = self._memory(session, user_id, memory_id)
            if claimed.rowcount == 1 or memory.follow_up_status == "shown":
                return memory
            if memory.follow_up_status == "pending":
                raise FollowUpUnavailable("follow_up_unavailable")
            raise FollowUpResolved("follow_up_resolved")

    def dismiss(self, user_id: str, memory_id: str) -> CompanionMemory:
        now = self._clock()
        with self._session_factory.begin() as session:
            claimed = session.execute(
                update(CompanionMemory)
                .where(
                    CompanionMemory.id == memory_id,
                    CompanionMemory.user_id == user_id,
                    CompanionMemory.companion_id == COMPANION_ID,
                    CompanionMemory.deleted_at.is_(None),
                    CompanionMemory.follow_up_status.in_(("pending", "shown")),
                )
                .values(
                    follow_up_status="dismissed",
                    follow_up_resolved_at=now,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            memory = self._memory(session, user_id, memory_id)
            if claimed.rowcount == 1 or memory.follow_up_status == "dismissed":
                return memory
            raise FollowUpResolved("follow_up_resolved")

    @staticmethod
    def _memory(
        session: Session,
        user_id: str,
        memory_id: str,
    ) -> CompanionMemory:
        memory = session.execute(
            select(CompanionMemory).where(
                CompanionMemory.id == memory_id,
                CompanionMemory.user_id == user_id,
                CompanionMemory.companion_id == COMPANION_ID,
                CompanionMemory.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if memory is None:
            raise FollowUpNotFound("follow_up_not_found")
        return memory
