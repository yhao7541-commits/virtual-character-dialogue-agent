from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utc_now
from app.db.models import Conversation, Message, User


_NOT_FOUND = "Conversation not found."
_UNAVAILABLE = "Conversation could not be created."
_INVALID_CURSOR = "invalid_cursor"
_CURSOR_FIELDS = {"v", "created_at", "id"}
_CURSOR_VERSION = 1


class ConversationError(Exception):
    """Public conversation-service error."""


class ConversationNotFound(ConversationError):
    """The requested conversation is not visible to the account."""


class ConversationUnavailable(ConversationError):
    """A conversation could not be created."""


class InvalidCursor(ConversationError):
    """A message-page cursor is invalid."""


@dataclass(frozen=True)
class MessagePage:
    items: list[Message]
    next_cursor: str | None


def _encode_cursor(message: Message) -> str:
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "created_at": created_at.astimezone(UTC).isoformat(),
            "id": message.id,
        },
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.b64decode(
            cursor + padding,
            altchars=b"-_",
            validate=True,
        )
        if base64.urlsafe_b64encode(decoded).decode().rstrip("=") != cursor:
            raise ValueError
        payload = json.loads(decoded)
        if not isinstance(payload, dict) or set(payload) != _CURSOR_FIELDS:
            raise ValueError
        if type(payload["v"]) is not int or payload["v"] != _CURSOR_VERSION:
            raise ValueError
        created_at_value = payload["created_at"]
        message_id = payload["id"]
        if not isinstance(created_at_value, str):
            raise ValueError
        if not isinstance(message_id, str) or not message_id.strip():
            raise ValueError
        created_at = datetime.fromisoformat(created_at_value)
        if (
            created_at.tzinfo is None
            or created_at.utcoffset() is None
            or created_at.utcoffset() != timedelta(0)
        ):
            raise ValueError
    except (
        binascii.Error,
        json.JSONDecodeError,
        UnicodeDecodeError,
        TypeError,
        ValueError,
    ):
        raise InvalidCursor(_INVALID_CURSOR) from None
    return created_at.astimezone(UTC), message_id


class ConversationService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get_current(self, user_id: str, companion_id: str) -> Conversation | None:
        with self._session_factory() as database_session:
            return database_session.execute(
                select(Conversation).where(
                    Conversation.user_id == user_id,
                    Conversation.companion_id == companion_id,
                    Conversation.status == "active",
                )
            ).scalar_one_or_none()

    def create(self, user_id: str, companion_id: str) -> Conversation:
        now = utc_now()
        conversation = Conversation(
            user_id=user_id,
            companion_id=companion_id,
            updated_at=now,
        )
        try:
            with self._session_factory.begin() as database_session:
                user_exists = database_session.execute(
                    select(User.id)
                    .where(
                        User.id == user_id,
                        User.deleted_at.is_(None),
                    )
                    .with_for_update()
                ).scalar_one_or_none()
                if user_exists is None:
                    raise ConversationUnavailable(_UNAVAILABLE)

                database_session.execute(
                    update(Conversation)
                    .where(
                        Conversation.user_id == user_id,
                        Conversation.companion_id == companion_id,
                        Conversation.status == "active",
                    )
                    .values(status="archived", updated_at=now)
                )
                database_session.add(conversation)
                database_session.flush()
        except IntegrityError:
            raise ConversationUnavailable(_UNAVAILABLE) from None

        return conversation

    def list_messages(
        self,
        user_id: str,
        conversation_id: str,
        *,
        companion_id: str | None = None,
        limit: int = 50,
        before: str | None = None,
    ) -> MessagePage:
        with self._session_factory() as database_session:
            ownership_filters = [
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            ]
            if companion_id is not None:
                ownership_filters.append(Conversation.companion_id == companion_id)
            owned_conversation = database_session.execute(
                select(Conversation.id).where(*ownership_filters)
            ).scalar_one_or_none()
            if owned_conversation is None:
                raise ConversationNotFound(_NOT_FOUND)

            statement = select(Message).where(
                Message.conversation_id == conversation_id
            )
            if before is not None:
                before_created_at, before_id = _decode_cursor(before)
                statement = statement.where(
                    or_(
                        Message.created_at < before_created_at,
                        and_(
                            Message.created_at == before_created_at,
                            Message.id < before_id,
                        ),
                    )
                )
            messages = list(
                database_session.scalars(
                    statement.order_by(
                        Message.created_at.desc(),
                        Message.id.desc(),
                    ).limit(limit + 1)
                ).all()
            )
            has_more = len(messages) > limit
            items = messages[:limit]
            next_cursor = _encode_cursor(items[-1]) if has_more else None
            items.reverse()
            return MessagePage(items=items, next_cursor=next_cursor)
