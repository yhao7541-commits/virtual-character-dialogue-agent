"""Idempotent product companion chat orchestration."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from langchain_core.messages import BaseMessage
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.agent.orchestrator import ProductGeneration
from app.companion.constants import COMPANION_ID, CompanionPersona
from app.companion.memory_service import (
    MemoryCandidate,
    MemoryProposalExtractor,
    MemoryService,
    normalize_content,
)
from app.companion.modes import (
    SupportModeClassifier,
    SupportModeSource,
    select_support_mode,
)
from app.companion.names import normalize_companion_name
from app.companion.prompts import (
    CompanionHistoryMessage,
    CompanionMemory as PromptMemory,
    CompanionTurnContext,
    DueFollowUp,
    build_companion_messages,
)
from app.core.config import Settings
from app.db.base import utc_now
from app.db.models import (
    ChatRequest,
    CompanionMemory,
    Conversation,
    MemoryProposal,
    Message,
    User,
)


class ProductReplyGenerator(Protocol):
    async def generate_product_reply(
        self,
        messages: list[BaseMessage],
    ) -> ProductGeneration: ...


class ChatError(Exception):
    """Stable public chat-service error."""


class ConversationNotFound(ChatError):
    pass


class ConversationUnavailable(ChatError):
    pass


class OnboardingRequired(ChatError):
    pass


class FollowUpNotFound(ChatError):
    pass


class FollowUpUnavailable(ChatError):
    pass


class ChatRequestConflict(ChatError):
    pass


class ChatRequestInProgress(ChatError):
    pass


class ChatRequestFailed(ChatError):
    pass


@dataclass(frozen=True)
class MessageSnapshot:
    id: str
    conversation_id: str
    role: str
    content: str
    support_mode: str | None
    risk_level: str | None
    response_source: str | None
    created_at: datetime


@dataclass(frozen=True)
class MemoryProposalSnapshot:
    id: str
    companion_id: str
    kind: str
    content: str
    reason_code: str
    follow_up_at: datetime | None
    status: str
    created_at: datetime
    resolved_at: datetime | None


@dataclass(frozen=True)
class ChatResult:
    request_id: str
    conversation_id: str
    support_mode: str
    support_mode_source: SupportModeSource
    user_message: MessageSnapshot
    assistant_message: MessageSnapshot
    memory_proposals: list[MemoryProposalSnapshot]


@dataclass(frozen=True)
class ChatReconciliation:
    status: Literal["not_found", "in_progress", "failed", "succeeded"]
    retry_after_seconds: int | None = None
    failure_code: str | None = None
    result: ChatResult | None = None


class ChatService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        classifier: SupportModeClassifier,
        reply_generator: ProductReplyGenerator,
        extractor: MemoryProposalExtractor,
        persona: CompanionPersona,
        memory_service: MemoryService | None = None,
        clock=utc_now,
        settings: Settings | None = None,
        timeout_seconds: int | None = None,
        confidence_threshold: float | None = None,
    ) -> None:
        resolved = settings or Settings()
        self._session_factory = session_factory
        self._classifier = classifier
        self._reply_generator = reply_generator
        self._extractor = extractor
        self._persona = persona
        self._clock = clock
        self._timeout_seconds = (
            resolved.chat_request_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        self._mode_settings = Settings(
            support_mode_confidence_threshold=(
                resolved.support_mode_confidence_threshold
                if confidence_threshold is None
                else confidence_threshold
            )
        )
        self._memory_service = memory_service or MemoryService(
            session_factory,
            clock=clock,
        )

    @staticmethod
    def request_fingerprint(
        conversation_id: str,
        message: str,
        support_mode: str | None,
        follow_up_memory_id: str | None,
    ) -> str:
        payload = {
            "conversation_id": _uuid(conversation_id),
            "follow_up_memory_id": (
                _uuid(follow_up_memory_id)
                if follow_up_memory_id is not None
                else None
            ),
            "message": _message(message),
            "support_mode": support_mode,
        }
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def chat(
        self,
        *,
        user_id: str,
        conversation_id: str,
        request_id: str,
        message: str,
        support_mode: str | None = None,
        follow_up_memory_id: str | None = None,
    ) -> ChatResult:
        conversation_id = _uuid(conversation_id)
        request_id = _uuid(request_id)
        follow_up_memory_id = (
            _uuid(follow_up_memory_id)
            if follow_up_memory_id is not None
            else None
        )
        message = _message(message)
        if support_mode not in {None, "listen", "comfort", "problem_solve"}:
            raise ValueError("invalid support_mode")
        fingerprint = self.request_fingerprint(
            conversation_id,
            message,
            support_mode,
            follow_up_memory_id,
        )

        try:
            preference = await asyncio.to_thread(
                self._start_request,
                user_id=user_id,
                conversation_id=conversation_id,
                request_id=request_id,
                fingerprint=fingerprint,
                follow_up_memory_id=follow_up_memory_id,
            )
        except DBAPIError:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                "persistence_failed",
            )
            raise ChatRequestFailed("persistence_failed") from None

        if isinstance(preference, ChatResult):
            return preference

        classification = await asyncio.to_thread(
            select_support_mode,
            message,
            request_override=support_mode,
            saved_preference=preference,
            classifier=self._classifier,
            settings=self._mode_settings,
        )
        try:
            context = await asyncio.to_thread(
                self._load_context,
                user_id,
                conversation_id,
                follow_up_memory_id,
                classification.mode,
                message,
            )
        except DBAPIError:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                "persistence_failed",
            )
            raise ChatRequestFailed("persistence_failed") from None
        except ChatError as exc:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                str(exc),
            )
            raise
        messages = build_companion_messages(context)
        try:
            generation = await self._reply_generator.generate_product_reply(messages)
        except Exception:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                "reply_provider_failed",
            )
            raise ChatRequestFailed("reply_provider_failed") from None

        try:
            candidates = await asyncio.to_thread(
                self._extractor.extract,
                message,
                generation.text,
            )
        except Exception:
            candidates = []
        candidates = (
            [
                candidate
                for candidate in candidates
                if _valid_candidate(candidate, message, self._clock())
            ]
            if isinstance(candidates, list)
            else []
        )

        try:
            return await asyncio.to_thread(
                self._complete,
                user_id=user_id,
                conversation_id=conversation_id,
                request_id=request_id,
                fingerprint=fingerprint,
                message=message,
                classification_mode=classification.mode,
                classification_source=classification.source,
                follow_up_memory_id=follow_up_memory_id,
                generation=generation,
                candidates=candidates,
            )
        except ChatError as exc:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                str(exc),
            )
            raise
        except Exception:
            await self._best_effort_mark_failed(
                user_id,
                request_id,
                fingerprint,
                "persistence_failed",
            )
            raise ChatRequestFailed("persistence_failed") from None

    async def reconcile(
        self,
        *,
        user_id: str,
        conversation_id: str,
        request_id: str,
        message: str,
        support_mode: str | None = None,
        follow_up_memory_id: str | None = None,
    ) -> ChatReconciliation:
        conversation_id = _uuid(conversation_id)
        request_id = _uuid(request_id)
        follow_up_memory_id = (
            _uuid(follow_up_memory_id)
            if follow_up_memory_id is not None
            else None
        )
        message = _message(message)
        if support_mode not in {None, "listen", "comfort", "problem_solve"}:
            raise ValueError("invalid support_mode")
        fingerprint = self.request_fingerprint(
            conversation_id,
            message,
            support_mode,
            follow_up_memory_id,
        )
        try:
            return await asyncio.to_thread(
                self._reconcile_request,
                user_id,
                conversation_id,
                request_id,
                fingerprint,
                self._clock(),
            )
        except DBAPIError:
            raise ChatRequestFailed("persistence_failed") from None

    def _start_request(
        self,
        *,
        user_id: str,
        conversation_id: str,
        request_id: str,
        fingerprint: str,
        follow_up_memory_id: str | None,
    ) -> str | None | ChatResult:
        now = self._clock()
        with self._session_factory() as session:
            existing = session.execute(
                select(ChatRequest.id).where(
                    ChatRequest.user_id == user_id,
                    ChatRequest.request_id == request_id,
                )
            ).scalar_one_or_none()
        if existing is not None:
            return self._replay_or_raise(
                user_id,
                conversation_id,
                request_id,
                fingerprint,
                now,
            )

        try:
            with self._session_factory.begin() as session:
                user = self._valid_user(session, user_id)
                self._valid_conversation(session, user_id, conversation_id)
                if follow_up_memory_id is not None:
                    self._valid_follow_up(session, user_id, follow_up_memory_id, now)
                session.add(
                    ChatRequest(
                        user_id=user_id,
                        request_id=request_id,
                        request_fingerprint=fingerprint,
                        conversation_id=conversation_id,
                        support_mode_source="error_fallback",
                        status="in_progress",
                        created_at=now,
                    )
                )
                session.flush()
                return user.support_preference
        except IntegrityError:
            with self._session_factory() as session:
                existing = session.execute(
                    select(ChatRequest.id).where(
                        ChatRequest.user_id == user_id,
                        ChatRequest.request_id == request_id,
                    )
                ).scalar_one_or_none()
            if existing is None:
                raise ChatRequestFailed("persistence_failed") from None
            return self._replay_or_raise(
                user_id,
                conversation_id,
                request_id,
                fingerprint,
                now,
            )

    def _replay_or_raise(
        self,
        user_id: str,
        conversation_id: str,
        request_id: str,
        fingerprint: str,
        now,
    ) -> ChatResult:
        reconciliation = self._reconcile_request(
            user_id,
            conversation_id,
            request_id,
            fingerprint,
            now,
        )
        if reconciliation.status == "succeeded":
            assert reconciliation.result is not None
            return reconciliation.result
        if reconciliation.status == "failed":
            raise ChatRequestFailed(reconciliation.failure_code or "request_failed")
        if reconciliation.status == "in_progress":
            raise ChatRequestInProgress("request_in_progress")
        raise ChatRequestFailed("persistence_failed")

    def _reconcile_request(
        self,
        user_id: str,
        conversation_id: str,
        request_id: str,
        fingerprint: str,
        now: datetime,
    ) -> ChatReconciliation:
        while True:
            with self._session_factory() as session:
                request = session.execute(
                    select(ChatRequest).where(
                        ChatRequest.user_id == user_id,
                        ChatRequest.request_id == request_id,
                    )
                ).scalar_one_or_none()
                if request is None:
                    conversation_exists = session.execute(
                        select(Conversation.id).where(
                            Conversation.id == conversation_id,
                            Conversation.user_id == user_id,
                            Conversation.companion_id == COMPANION_ID,
                        )
                    ).scalar_one_or_none()
                    if conversation_exists is None:
                        raise ConversationNotFound("conversation_not_found")
                    return ChatReconciliation(status="not_found")
                if request.request_fingerprint != fingerprint:
                    raise ChatRequestConflict("request_id_conflict")
                if request.status == "succeeded":
                    return ChatReconciliation(
                        status="succeeded",
                        result=self._result_from_request(session, request),
                    )
                if request.status == "failed":
                    return ChatReconciliation(
                        status="failed",
                        failure_code=request.failure_code or "request_failed",
                    )
                deadline = request.created_at + timedelta(
                    seconds=self._timeout_seconds
                )
                remaining = (deadline - now).total_seconds()

            if remaining > 0:
                return ChatReconciliation(
                    status="in_progress",
                    retry_after_seconds=min(
                        max(1, self._timeout_seconds),
                        max(1, math.ceil(remaining)),
                    ),
                )
            cutoff = now - timedelta(seconds=self._timeout_seconds)
            with self._session_factory.begin() as session:
                claimed = session.execute(
                    update(ChatRequest)
                    .where(
                        ChatRequest.user_id == user_id,
                        ChatRequest.request_id == request_id,
                        ChatRequest.request_fingerprint == fingerprint,
                        ChatRequest.status == "in_progress",
                        ChatRequest.created_at <= cutoff,
                    )
                    .values(
                        status="failed",
                        failure_code="request_abandoned",
                        resolved_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
            if claimed.rowcount == 1:
                return ChatReconciliation(
                    status="failed",
                    failure_code="request_abandoned",
                )

    def _load_context(
        self,
        user_id: str,
        conversation_id: str,
        follow_up_memory_id: str | None,
        mode: str,
        message: str,
    ) -> CompanionTurnContext:
        with self._session_factory() as session:
            user = self._valid_user(session, user_id)
            companion_name = normalize_companion_name(user.companion_name or "")
            history_rows = list(
                session.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at.desc(), Message.id.desc())
                    .limit(16)
                )
            )
            memory_statement = select(CompanionMemory).where(
                CompanionMemory.user_id == user_id,
                CompanionMemory.companion_id == COMPANION_ID,
                CompanionMemory.deleted_at.is_(None),
            )
            if follow_up_memory_id is not None:
                memory_statement = memory_statement.where(
                    CompanionMemory.id != follow_up_memory_id
                )
            memory_rows = list(
                session.scalars(
                    memory_statement.order_by(
                        CompanionMemory.updated_at.desc(),
                        CompanionMemory.id.desc(),
                    ).limit(8)
                )
            )
            follow_up = (
                self._valid_follow_up(
                    session,
                    user_id,
                    follow_up_memory_id,
                    self._clock(),
                )
                if follow_up_memory_id is not None
                else None
            )

        history = [
            CompanionHistoryMessage(
                id=item.id,
                role=item.role,
                content=item.content,
                created_at=item.created_at,
            )
            for item in reversed(history_rows)
            if item.role in {"user", "assistant"}
        ]
        memories = [
            PromptMemory(
                id=item.id,
                companion_id=item.companion_id,
                content=item.content,
                updated_at=item.updated_at,
            )
            for item in reversed(memory_rows)
        ]
        due = (
            DueFollowUp(
                id=follow_up.id,
                companion_id=follow_up.companion_id,
                content=follow_up.content,
                due_at=follow_up.follow_up_at,
            )
            if follow_up is not None
            else None
        )
        return CompanionTurnContext(
            persona=self._persona,
            companion_name=companion_name,
            mode=mode,
            history=history,
            memories=memories,
            follow_up=due,
            user_text=message,
        )

    def _complete(
        self,
        *,
        user_id: str,
        conversation_id: str,
        request_id: str,
        fingerprint: str,
        message: str,
        classification_mode: str,
        classification_source: SupportModeSource,
        follow_up_memory_id: str | None,
        generation: ProductGeneration,
        candidates: list[MemoryCandidate],
    ) -> ChatResult:
        now = self._clock()
        with self._session_factory.begin() as session:
            self._valid_user(session, user_id)
            conversation = self._valid_conversation(
                session,
                user_id,
                conversation_id,
            )
            request = session.execute(
                select(ChatRequest)
                .where(
                    ChatRequest.user_id == user_id,
                    ChatRequest.request_id == request_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if request is None or request.request_fingerprint != fingerprint:
                raise ChatRequestConflict("request_id_conflict")
            if request.status != "in_progress":
                if request.status == "succeeded":
                    return self._result_from_request(session, request)
                raise ChatRequestFailed(request.failure_code or "request_failed")
            follow_up = (
                self._valid_follow_up(
                    session,
                    user_id,
                    follow_up_memory_id,
                    now,
                )
                if follow_up_memory_id is not None
                else None
            )

            user_message = Message(
                conversation_id=conversation_id,
                role="user",
                content=message,
                support_mode=classification_mode,
                response_source=None,
                created_at=now,
            )
            session.add(user_message)
            session.flush()
            assistant_at = self._clock()
            if assistant_at <= now:
                assistant_at = now + timedelta(microseconds=1)
            assistant_message = Message(
                conversation_id=conversation_id,
                role="assistant",
                content=generation.text,
                support_mode=classification_mode,
                response_source="model",
                provider=generation.provider,
                model=generation.model,
                latency_ms=generation.latency_ms,
                created_at=assistant_at,
            )
            session.add(assistant_message)
            session.flush()
            proposals = self._memory_service.create_proposals_in_session(
                session,
                user_id,
                user_message.id,
                candidates,
            )
            if follow_up is not None:
                completed = session.execute(
                    update(CompanionMemory)
                    .where(
                        CompanionMemory.id == follow_up.id,
                        CompanionMemory.user_id == user_id,
                        CompanionMemory.companion_id == COMPANION_ID,
                        CompanionMemory.deleted_at.is_(None),
                        CompanionMemory.follow_up_at <= now,
                        CompanionMemory.follow_up_status.in_(("pending", "shown")),
                    )
                    .values(
                        follow_up_status="completed",
                        follow_up_resolved_at=now,
                        updated_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                if completed.rowcount != 1:
                    raise FollowUpUnavailable("follow_up_unavailable")
            conversation.last_message_at = assistant_at
            conversation.updated_at = assistant_at
            request.support_mode_source = classification_source
            request.user_message_id = user_message.id
            request.assistant_message_id = assistant_message.id
            request.status = "succeeded"
            request.failure_code = None
            request.resolved_at = assistant_at
            session.flush()
            result = ChatResult(
                request_id=request_id,
                conversation_id=conversation_id,
                support_mode=classification_mode,
                support_mode_source=classification_source,
                user_message=_message_snapshot(user_message),
                assistant_message=_message_snapshot(assistant_message),
                memory_proposals=[_proposal_snapshot(item) for item in proposals],
            )
        return result

    async def _best_effort_mark_failed(
        self,
        user_id: str,
        request_id: str,
        fingerprint: str,
        failure_code: str,
    ) -> None:
        try:
            await asyncio.to_thread(
                self._mark_failed,
                user_id,
                request_id,
                fingerprint,
                failure_code,
            )
        except Exception:
            return

    def _mark_failed(
        self,
        user_id: str,
        request_id: str,
        fingerprint: str,
        failure_code: str,
    ) -> None:
        try:
            with self._session_factory.begin() as session:
                session.execute(
                    update(ChatRequest)
                    .where(
                        ChatRequest.user_id == user_id,
                        ChatRequest.request_id == request_id,
                        ChatRequest.request_fingerprint == fingerprint,
                        ChatRequest.status == "in_progress",
                    )
                    .values(
                        status="failed",
                        failure_code=failure_code,
                        resolved_at=self._clock(),
                    )
                    .execution_options(synchronize_session=False)
                )
        except Exception:
            return

    @staticmethod
    def _valid_user(session: Session, user_id: str) -> User:
        user = session.execute(
            select(User).where(User.id == user_id, User.deleted_at.is_(None))
        ).scalar_one_or_none()
        if user is None:
            raise ConversationNotFound("conversation_not_found")
        if (
            user.support_preference is None
            or user.ai_disclosure_acknowledged_at is None
        ):
            raise OnboardingRequired("onboarding_required")
        try:
            if user.companion_name is None:
                raise ValueError
            normalize_companion_name(user.companion_name)
        except (TypeError, ValueError):
            raise OnboardingRequired("onboarding_required") from None
        return user

    @staticmethod
    def _valid_conversation(
        session: Session,
        user_id: str,
        conversation_id: str,
    ) -> Conversation:
        conversation = session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        ).scalar_one_or_none()
        if conversation is None or conversation.companion_id != COMPANION_ID:
            raise ConversationNotFound("conversation_not_found")
        if conversation.status != "active":
            raise ConversationUnavailable("conversation_unavailable")
        return conversation

    @staticmethod
    def _valid_follow_up(
        session: Session,
        user_id: str,
        memory_id: str,
        now,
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
        if (
            memory.follow_up_at is None
            or memory.follow_up_at > now
            or memory.follow_up_status not in {"pending", "shown"}
        ):
            raise FollowUpUnavailable("follow_up_unavailable")
        return memory

    @staticmethod
    def _result_from_request(
        session: Session,
        request: ChatRequest,
    ) -> ChatResult:
        conversation_exists = session.execute(
            select(Conversation.id).where(
                Conversation.id == request.conversation_id,
                Conversation.user_id == request.user_id,
                Conversation.companion_id == COMPANION_ID,
            )
        ).scalar_one_or_none()
        user_message = session.execute(
            select(Message).where(
                Message.id == request.user_message_id,
                Message.conversation_id == request.conversation_id,
                Message.role == "user",
            )
        ).scalar_one_or_none()
        assistant_message = session.execute(
            select(Message).where(
                Message.id == request.assistant_message_id,
                Message.conversation_id == request.conversation_id,
                Message.role == "assistant",
            )
        ).scalar_one_or_none()
        if (
            conversation_exists is None
            or user_message is None
            or assistant_message is None
        ):
            raise ChatRequestFailed("persistence_failed")
        proposals = list(
            session.scalars(
                select(MemoryProposal)
                .where(
                    MemoryProposal.source_message_id == user_message.id,
                    MemoryProposal.user_id == request.user_id,
                    MemoryProposal.companion_id == COMPANION_ID,
                )
                .order_by(MemoryProposal.created_at.asc(), MemoryProposal.id.asc())
            )
        )
        return ChatResult(
            request_id=request.request_id,
            conversation_id=request.conversation_id,
            support_mode=assistant_message.support_mode or "listen",
            support_mode_source=request.support_mode_source,
            user_message=_message_snapshot(user_message),
            assistant_message=_message_snapshot(assistant_message),
            memory_proposals=[_proposal_snapshot(item) for item in proposals],
        )


def _uuid(value: str) -> str:
    return str(UUID(value))


def _message(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("invalid message")
    normalized = value.strip()
    if not 1 <= len(normalized) <= 4000:
        raise ValueError("invalid message")
    return normalized


def _valid_candidate(candidate: object, source: str, now) -> bool:
    if not isinstance(candidate, MemoryCandidate):
        return False
    try:
        content = normalize_content(candidate.content).casefold()
        follow_up_at = candidate.follow_up_at
        if follow_up_at is not None and (
            follow_up_at.tzinfo is None
            or follow_up_at.utcoffset() is None
            or follow_up_at <= now
        ):
            return False
    except (AttributeError, TypeError, ValueError):
        return False
    normalized_source = " ".join(
        unicodedata.normalize("NFKC", source).split()
    ).casefold()
    return bool(content) and content in normalized_source


def _message_snapshot(message: Message) -> MessageSnapshot:
    return MessageSnapshot(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        support_mode=message.support_mode,
        risk_level=message.risk_level,
        response_source=message.response_source,
        created_at=message.created_at,
    )


def _proposal_snapshot(proposal: MemoryProposal) -> MemoryProposalSnapshot:
    return MemoryProposalSnapshot(
        id=proposal.id,
        companion_id=proposal.companion_id,
        kind=proposal.kind,
        content=proposal.content,
        reason_code=proposal.reason_code,
        follow_up_at=proposal.follow_up_at,
        status=proposal.status,
        created_at=proposal.created_at,
        resolved_at=proposal.resolved_at,
    )
