from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utc_now
from app.db.models import Conversation, Message, User


_NOT_FOUND = "Conversation not found."
_UNAVAILABLE = "Conversation could not be created."


class ConversationError(Exception):
    """Public conversation-service error."""


class ConversationNotFound(ConversationError):
    """The requested conversation is not visible to the account."""


class ConversationUnavailable(ConversationError):
    """A conversation could not be created."""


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

    def list_messages(self, user_id: str, conversation_id: str) -> list[Message]:
        with self._session_factory() as database_session:
            owned_conversation = database_session.execute(
                select(Conversation.id).where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
            ).scalar_one_or_none()
            if owned_conversation is None:
                raise ConversationNotFound(_NOT_FOUND)

            return list(
                database_session.scalars(
                    select(Message)
                    .join(
                        Conversation,
                        Message.conversation_id == Conversation.id,
                    )
                    .where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == user_id,
                    )
                    .order_by(Message.created_at, Message.id)
                ).all()
            )
