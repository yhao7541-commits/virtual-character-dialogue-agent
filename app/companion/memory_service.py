from __future__ import annotations

import base64
import binascii
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.companion.constants import COMPANION_ID
from app.db.base import utc_now
from app.db.models import CompanionMemory, Conversation, MemoryProposal, Message
from app.llm.llm_client import BaseLLMClient


MISSING = object()
_KINDS = {"event", "emotion", "preference", "follow_up"}
_REASONS = {
    "future_event": {"event", "follow_up"},
    "stated_preference": {"preference"},
    "explicit_follow_up": {"follow_up"},
    "emotion_context": {"emotion"},
}
_STATUSES = {"pending", "approved", "rejected", "edited"}
_CURSOR_KEYS = {"v", "at", "id"}


class MemoryError(Exception):
    """Stable public memory-service error."""


class InvalidCursor(MemoryError):
    pass


class SensitiveMemoryContent(MemoryError):
    pass


class InvalidFollowUpAt(MemoryError):
    pass


class InvalidMemorySource(MemoryError):
    pass


class MemoryProposalNotFound(MemoryError):
    pass


class MemoryNotFound(MemoryError):
    pass


class ProposalResolved(MemoryError):
    pass


class FollowUpResolved(MemoryError):
    pass


class _ProposalRace(Exception):
    pass


@dataclass(frozen=True)
class MemoryCandidate:
    kind: str
    content: str
    reason_code: str
    follow_up_at: datetime | None


@dataclass(frozen=True)
class MemoryPage:
    items: list[CompanionMemory]
    next_cursor: str | None


@dataclass(frozen=True)
class ProposalPage:
    items: list[MemoryProposal]
    next_cursor: str | None


class MemoryProposalExtractor(Protocol):
    def extract(
        self,
        user_message: str,
        assistant_reply: str,
    ) -> list[MemoryCandidate]: ...


def normalize_content(content: str) -> str:
    if not isinstance(content, str):
        raise ValueError("invalid memory content")
    normalized = " ".join(unicodedata.normalize("NFKC", content).split())
    if not 1 <= len(normalized) <= 500:
        raise ValueError("invalid memory content")
    return normalized


def _aware_future(value: datetime | None, now: datetime) -> datetime | None:
    normalized = _aware_datetime(value)
    if normalized is None:
        return None
    if normalized <= now.astimezone(UTC):
        raise InvalidFollowUpAt("invalid_follow_up_at")
    return normalized


def _aware_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidFollowUpAt("invalid_follow_up_at")
    return value.astimezone(UTC)


class MemorySensitivityPolicy:
    _RULES = {
        category: tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
        for category, patterns in {
            "health_diagnosis_treatment_medication_crisis": (
                r"(?:诊断|确诊|治疗|用药|服药|处方|病历|癌症|抑郁症|焦虑症|糖尿病|高血压|降压药|安眠药|胰岛素|自杀|自残)",
                r"(?:患有|得了|查出|确诊(?:了|为)?|诊断(?:为|出)?)\s*[\u4e00-\u9fff]{1,12}(?:病|癌|瘤|症)",
                r"(?:每天|每日|长期)?(?:在)?(?:吃|服用|使用|注射)\s*(?:舍曲林|胰岛素|二甲双胍|阿司匹林|降压药|安眠药|处方药|药物)",
                r"(?:吞(?:了|下)?\s*\d+\s*片|过量服用|服药过量)",
                r"\b(?:diagnosed|diagnosis|treatment|medication|prescription|diabetes|hypertension|insulin|overdose)\b",
                r"\b(?:take|takes|taking)\s+(?:sertraline|insulin|metformin|aspirin|medication|medicine|pills?)(?:\s+(?:daily|every day))?\b",
                r"\b(?:suicid(?:e|al)|self[- ]?harm|swallow(?:ed)?\s+\d+\s+(?:sleeping\s+)?pills?)\b",
            ),
            "sexual_experience": (
                r"(?:性经历|性生活|性行为|发生关系|发生过关系)",
                r"\b(?:sexual experience|had sex|have sex|slept with (?:my )?(?:ex|partner|boyfriend|girlfriend|husband|wife))\b",
            ),
            "identity_credentials_secrets": (
                r"(?:身份证|护照(?:号码|号)?|驾照|社保号|government id|passport(?: number)?)\s*(?:is|是|[:：])?\s*[A-Z0-9-]{6,}",
                r"\b\d{17}[\dXx]\b",
                r"(?:\b(?:password|passwd|passcode|PIN|access[_ -]?token|api[_ -]?key|api[_ -]?secret|client[_ -]?secret)\b|密码|口令|验证码|登录密钥)\s*(?:is|是|为|[:：])?\s*[A-Z0-9@._-]{4,}",
            ),
            "exact_address_direct_contact": (
                r"(?:省|市|区|县|街道|路|街|巷).{0,30}(?:号|栋|单元|室)",
                r"\b\d{1,6}\s+[A-Z0-9.' -]{1,50}\s(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b",
                r"(?<!\d)1[3-9]\d{9}(?!\d)",
                r"(?:电话|座机|phone|tel)\s*[:：]?\s*(?:\+\d{1,3}[- ]?)?\d{2,4}[- ]\d{6,8}\b",
                r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
                r"(?:微信号|微信(?:ID|账号)?|WeChat\s*(?:ID)?|QQ|Telegram)\s*[:：]?\s*@?[A-Z0-9_-]{5,}",
                r"(?:我的)?微信(?:号|ID|账号)?\s*(?:是|为|[:：])?\s*@?[A-Z0-9_-]{5,}",
            ),
            "bank_payment_debt_detailed_finance": (
                r"(?:银行卡|信用卡|卡号|支付宝账号|支付账户|bank account|credit card)",
                r"(?:欠债|债务|贷款|\bin debt\b|\boutstanding loan\b)",
                r"(?:账户余额|余额|基金持仓|股票持仓|工资|薪资|月薪|年薪|净资产|详细资产|收入|存款|欠债|债务|贷款|account balance|fund holdings|stock holdings|salary|net worth).{0,24}(?:[$¥￥]?\s*\d[\d,.]*\s*(?:元|万元|万|美元|dollars?)?)",
                r"\b(?:\d[ -]?){13,19}\b",
            ),
        }.items()
    }

    def is_sensitive(self, content: str) -> bool:
        normalized = unicodedata.normalize("NFKC", content)
        contact_normalized = re.sub(r"(?<=\d)[\s-]+(?=\d)", "", normalized)
        return any(
            pattern.search(normalized) or pattern.search(contact_normalized)
            for patterns in self._RULES.values()
            for pattern in patterns
        )

    def validate(self, content: str) -> str:
        if self.is_sensitive(content):
            raise SensitiveMemoryContent("sensitive_memory_content")
        return content


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class LLMMemoryProposalExtractor:
    def __init__(
        self,
        llm_client: BaseLLMClient,
        *,
        clock=utc_now,
        product_timezone: str = "Asia/Shanghai",
        sensitivity_policy: MemorySensitivityPolicy | None = None,
    ) -> None:
        self._llm_client = llm_client
        self._clock = clock
        self._product_timezone = product_timezone
        self._timezone = ZoneInfo(product_timezone)
        self._sensitivity = sensitivity_policy or MemorySensitivityPolicy()

    def extract(
        self,
        user_message: str,
        assistant_reply: str,
    ) -> list[MemoryCandidate]:
        del assistant_reply
        try:
            now = self._clock()
            local_now_text = now.astimezone(self._timezone).isoformat()
            raw = self._llm_client.generate(
                [
                    SystemMessage(
                        content=(
                            "Return only a JSON array. Each object must contain exactly "
                            "kind, content, reason_code, follow_up_at. "
                            "Extract only facts, preferences, ordinary emotions, "
                            "or follow-up intent explicitly stated in the current "
                            "user_message. candidate.content must be a direct substring "
                            "or whitespace/Unicode-normalized quote from user_message. "
                            "You must not add guesses, advice, role settings, or facts "
                            "not directly quoted from the user. "
                            "kind: event|emotion|preference|follow_up; reason_code: "
                            "future_event|stated_preference|explicit_follow_up|emotion_context. "
                            "follow_up_at is null or an ISO-8601 timezone-aware timestamp. "
                            f"Product timezone: {self._product_timezone}. "
                            f"Current local time: {local_now_text}. "
                            "Resolve relative dates such as today and tomorrow from this "
                            "timezone and local time."
                        )
                    ),
                    HumanMessage(
                        content=json.dumps(
                            {
                                "user_message": user_message,
                                "product_timezone": self._product_timezone,
                                "current_local_time": local_now_text,
                            },
                            ensure_ascii=False,
                        )
                    ),
                ]
            )
            payload = json.loads(raw, object_pairs_hook=_strict_object)
            if not isinstance(payload, list):
                raise ValueError("not an array")
            candidates: list[MemoryCandidate] = []
            seen = set()
            for item in payload:
                if not isinstance(item, dict) or set(item) != {
                    "kind",
                    "content",
                    "reason_code",
                    "follow_up_at",
                }:
                    raise ValueError("invalid fields")
                kind = item["kind"]
                reason = item["reason_code"]
                if kind not in _KINDS or reason not in _REASONS:
                    raise ValueError("invalid enum")
                if kind not in _REASONS[reason]:
                    raise ValueError("inconsistent reason")
                content = normalize_content(item["content"])
                if not _has_user_anchor(content, user_message):
                    continue
                if self._sensitivity.is_sensitive(content):
                    continue
                raw_follow_up = item["follow_up_at"]
                if raw_follow_up is None:
                    follow_up_at = None
                elif isinstance(raw_follow_up, str):
                    follow_up_at = _aware_future(
                        datetime.fromisoformat(raw_follow_up),
                        now,
                    )
                else:
                    raise ValueError("invalid follow up")
                if reason in {"future_event", "explicit_follow_up"} and follow_up_at is None:
                    raise ValueError("follow up required")
                key = (kind, content, follow_up_at)
                if key not in seen:
                    seen.add(key)
                    candidates.append(
                        MemoryCandidate(kind, content, reason, follow_up_at)
                    )
            return candidates
        except Exception:
            return []


def _has_user_anchor(content: str, user_message: str) -> bool:
    candidate = " ".join(unicodedata.normalize("NFKC", content).split()).casefold()
    source = " ".join(
        unicodedata.normalize("NFKC", user_message).split()
    ).casefold()
    return candidate in source


def _encode_cursor(at: datetime, item_id: str) -> str:
    payload = json.dumps(
        {"v": 1, "at": at.astimezone(UTC).isoformat(), "id": item_id},
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(value: str) -> tuple[datetime, str]:
    try:
        padding = "=" * (-len(value) % 4)
        decoded = base64.b64decode(value + padding, altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(decoded).decode().rstrip("=") != value:
            raise ValueError
        payload = json.loads(decoded, object_pairs_hook=_strict_object)
        if (
            not isinstance(payload, dict)
            or set(payload) != _CURSOR_KEYS
            or type(payload["v"]) is not int
            or payload["v"] != 1
            or not isinstance(payload["id"], str)
            or not payload["id"]
        ):
            raise ValueError
        at = datetime.fromisoformat(payload["at"])
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError
        return at.astimezone(UTC), payload["id"]
    except (
        binascii.Error,
        json.JSONDecodeError,
        UnicodeDecodeError,
        TypeError,
        ValueError,
    ):
        raise InvalidCursor("invalid_cursor") from None


class MemoryService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock=utc_now,
        sensitivity_policy: MemorySensitivityPolicy | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._sensitivity = sensitivity_policy or MemorySensitivityPolicy()

    def create_proposals(
        self,
        user_id: str,
        source_message_id: str,
        candidates: list[MemoryCandidate],
    ) -> list[MemoryProposal]:
        with self._session_factory.begin() as session:
            return self.create_proposals_in_session(
                session,
                user_id,
                source_message_id,
                candidates,
            )

    def create_proposals_in_session(
        self,
        session: Session,
        user_id: str,
        source_message_id: str,
        candidates: list[MemoryCandidate],
    ) -> list[MemoryProposal]:
        """Validate and add proposals without committing the caller's transaction."""
        valid_source = session.execute(
            select(Message.id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.id == source_message_id,
                Message.role == "user",
                Conversation.user_id == user_id,
                Conversation.companion_id == COMPANION_ID,
            )
        ).scalar_one_or_none()
        if valid_source is None:
            raise InvalidMemorySource("invalid_memory_source")
        seen = {
            (
                kind,
                content,
                follow_up_at.astimezone(UTC) if follow_up_at else None,
            )
            for kind, content, follow_up_at in session.execute(
                select(
                    MemoryProposal.kind,
                    MemoryProposal.content,
                    MemoryProposal.follow_up_at,
                ).where(
                    MemoryProposal.user_id == user_id,
                    MemoryProposal.companion_id == COMPANION_ID,
                    MemoryProposal.source_message_id == source_message_id,
                )
            )
        }
        created = []
        for candidate in candidates:
            content = normalize_content(candidate.content)
            if self._sensitivity.is_sensitive(content):
                continue
            follow_up_at = _aware_future(candidate.follow_up_at, self._clock())
            if (
                candidate.kind not in _KINDS
                or candidate.reason_code not in _REASONS
                or candidate.kind not in _REASONS[candidate.reason_code]
                or (
                    candidate.reason_code in {"future_event", "explicit_follow_up"}
                    and follow_up_at is None
                )
            ):
                continue
            key = (candidate.kind, content, follow_up_at)
            if key in seen:
                continue
            seen.add(key)
            proposal = MemoryProposal(
                user_id=user_id,
                companion_id=COMPANION_ID,
                source_message_id=source_message_id,
                kind=candidate.kind,
                content=content,
                reason_code=candidate.reason_code,
                follow_up_at=follow_up_at,
            )
            session.add(proposal)
            created.append(proposal)
        session.flush()
        return created

    def list_proposals(
        self,
        user_id: str,
        *,
        status: str = "pending",
        limit: int = 50,
        before: str | None = None,
    ) -> ProposalPage:
        if status not in _STATUSES:
            raise ValueError("invalid proposal status")
        statement = select(MemoryProposal).where(
            MemoryProposal.user_id == user_id,
            MemoryProposal.companion_id == COMPANION_ID,
            MemoryProposal.status == status,
        )
        if before is not None:
            at, item_id = _decode_cursor(before)
            statement = statement.where(
                or_(
                    MemoryProposal.created_at < at,
                    and_(
                        MemoryProposal.created_at == at,
                        MemoryProposal.id < item_id,
                    ),
                )
            )
        with self._session_factory() as session:
            rows = list(
                session.scalars(
                    statement.order_by(
                        MemoryProposal.created_at.desc(),
                        MemoryProposal.id.desc(),
                    ).limit(limit + 1)
                )
            )
        items = rows[:limit]
        cursor = (
            _encode_cursor(items[-1].created_at, items[-1].id)
            if len(rows) > limit
            else None
        )
        return ProposalPage(items, cursor)

    def list_memories(
        self,
        user_id: str,
        *,
        limit: int = 50,
        before: str | None = None,
    ) -> MemoryPage:
        statement = select(CompanionMemory).where(
            CompanionMemory.user_id == user_id,
            CompanionMemory.companion_id == COMPANION_ID,
            CompanionMemory.deleted_at.is_(None),
        )
        if before is not None:
            at, item_id = _decode_cursor(before)
            statement = statement.where(
                or_(
                    CompanionMemory.updated_at < at,
                    and_(
                        CompanionMemory.updated_at == at,
                        CompanionMemory.id < item_id,
                    ),
                )
            )
        with self._session_factory() as session:
            rows = list(
                session.scalars(
                    statement.order_by(
                        CompanionMemory.updated_at.desc(),
                        CompanionMemory.id.desc(),
                    ).limit(limit + 1)
                )
            )
        items = rows[:limit]
        cursor = (
            _encode_cursor(items[-1].updated_at, items[-1].id)
            if len(rows) > limit
            else None
        )
        return MemoryPage(items, cursor)

    def approve(self, user_id: str, proposal_id: str) -> CompanionMemory:
        try:
            with self._session_factory.begin() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                existing = self._memory_for_proposal(session, proposal.id)
                if proposal.status == "approved" and existing is not None:
                    return existing
                if proposal.status != "pending":
                    raise ProposalResolved("proposal_resolved")
                self._sensitivity.validate(proposal.content)
                now = self._clock()
                _aware_future(proposal.follow_up_at, now)
                claimed = session.execute(
                    update(MemoryProposal)
                    .where(
                        MemoryProposal.id == proposal.id,
                        MemoryProposal.user_id == user_id,
                        MemoryProposal.companion_id == COMPANION_ID,
                        MemoryProposal.status == "pending",
                    )
                    .values(status="approved", resolved_at=now)
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount != 1:
                    raise _ProposalRace
                memory = self._new_memory(proposal)
                session.add(memory)
                session.flush()
                return memory
        except _ProposalRace:
            with self._session_factory() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                existing = self._memory_for_proposal(session, proposal.id)
                if proposal.status == "approved" and existing is not None:
                    return existing
            raise ProposalResolved("proposal_resolved") from None
        except IntegrityError:
            with self._session_factory() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                existing = self._memory_for_proposal(session, proposal.id)
                if existing is not None and proposal.status == "approved":
                    return existing
            raise

    def reject(self, user_id: str, proposal_id: str) -> MemoryProposal:
        try:
            with self._session_factory.begin() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                if proposal.status == "rejected":
                    return proposal
                if proposal.status != "pending":
                    raise ProposalResolved("proposal_resolved")
                claimed = session.execute(
                    update(MemoryProposal)
                    .where(
                        MemoryProposal.id == proposal.id,
                        MemoryProposal.user_id == user_id,
                        MemoryProposal.companion_id == COMPANION_ID,
                        MemoryProposal.status == "pending",
                    )
                    .values(status="rejected", resolved_at=self._clock())
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount != 1:
                    raise _ProposalRace
                session.refresh(proposal)
                return proposal
        except _ProposalRace:
            with self._session_factory() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                if proposal.status == "rejected":
                    return proposal
            raise ProposalResolved("proposal_resolved") from None

    def edit_and_approve(
        self,
        user_id: str,
        proposal_id: str,
        *,
        content=MISSING,
        follow_up_at=MISSING,
    ) -> CompanionMemory:
        if content is MISSING and follow_up_at is MISSING:
            raise ValueError("at least one field is required")
        provided_content = (
            MISSING if content is MISSING else normalize_content(content)
        )
        if provided_content is not MISSING:
            self._sensitivity.validate(provided_content)
        provided_follow_up = (
            MISSING if follow_up_at is MISSING else _aware_datetime(follow_up_at)
        )
        try:
            with self._session_factory.begin() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                final_content = (
                    proposal.content
                    if provided_content is MISSING
                    else provided_content
                )
                self._sensitivity.validate(final_content)
                requested_follow_up = (
                    proposal.follow_up_at
                    if provided_follow_up is MISSING
                    else provided_follow_up
                )
                if proposal.status == "edited":
                    return self._matching_edited_memory(
                        session,
                        proposal,
                        final_content,
                        requested_follow_up,
                    )
                if proposal.status != "pending":
                    raise ProposalResolved("proposal_resolved")
                final_follow_up = _aware_future(
                    requested_follow_up,
                    self._clock(),
                )
                now = self._clock()
                claimed = session.execute(
                    update(MemoryProposal)
                    .where(
                        MemoryProposal.id == proposal.id,
                        MemoryProposal.user_id == user_id,
                        MemoryProposal.companion_id == COMPANION_ID,
                        MemoryProposal.status == "pending",
                    )
                    .values(
                        content=final_content,
                        follow_up_at=final_follow_up,
                        status="edited",
                        resolved_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount != 1:
                    raise _ProposalRace
                memory = CompanionMemory(
                    user_id=proposal.user_id,
                    companion_id=proposal.companion_id,
                    proposal_id=proposal.id,
                    kind=proposal.kind,
                    content=final_content,
                    follow_up_at=final_follow_up,
                    follow_up_status="pending" if final_follow_up else "none",
                )
                session.add(memory)
                session.flush()
                return memory
        except (_ProposalRace, IntegrityError):
            with self._session_factory() as session:
                proposal = self._proposal(session, user_id, proposal_id)
                final_content = (
                    proposal.content
                    if provided_content is MISSING
                    else provided_content
                )
                requested_follow_up = (
                    proposal.follow_up_at
                    if provided_follow_up is MISSING
                    else provided_follow_up
                )
                return self._matching_edited_memory(
                    session,
                    proposal,
                    final_content,
                    requested_follow_up,
                )

    def update_memory(
        self,
        user_id: str,
        memory_id: str,
        *,
        content=MISSING,
        follow_up_at=MISSING,
    ) -> CompanionMemory:
        if content is MISSING and follow_up_at is MISSING:
            raise ValueError("at least one field is required")
        with self._session_factory.begin() as session:
            memory = self._memory(session, user_id, memory_id)
            if content is not MISSING:
                normalized = normalize_content(content)
                self._sensitivity.validate(normalized)
                memory.content = normalized
            if follow_up_at is not MISSING:
                if memory.follow_up_status in {"dismissed", "completed"}:
                    if memory.follow_up_at != follow_up_at:
                        raise FollowUpResolved("follow_up_resolved")
                else:
                    normalized_at = _aware_future(follow_up_at, self._clock())
                    memory.follow_up_at = normalized_at
                    memory.follow_up_status = (
                        "none" if normalized_at is None else "pending"
                    )
                    memory.follow_up_shown_at = None
                    memory.follow_up_resolved_at = None
            memory.updated_at = self._clock()
            session.flush()
            return memory

    def delete_memory(self, user_id: str, memory_id: str) -> None:
        with self._session_factory.begin() as session:
            memory = self._memory(session, user_id, memory_id)
            memory.deleted_at = self._clock()

    def _proposal(
        self, session: Session, user_id: str, proposal_id: str
    ) -> MemoryProposal:
        proposal = session.execute(
            select(MemoryProposal)
            .where(
                MemoryProposal.id == proposal_id,
                MemoryProposal.user_id == user_id,
                MemoryProposal.companion_id == COMPANION_ID,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if proposal is None:
            raise MemoryProposalNotFound("memory_proposal_not_found")
        return proposal

    def _memory(
        self, session: Session, user_id: str, memory_id: str
    ) -> CompanionMemory:
        memory = session.execute(
            select(CompanionMemory)
            .where(
                CompanionMemory.id == memory_id,
                CompanionMemory.user_id == user_id,
                CompanionMemory.companion_id == COMPANION_ID,
                CompanionMemory.deleted_at.is_(None),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if memory is None:
            raise MemoryNotFound("memory_not_found")
        return memory

    @staticmethod
    def _memory_for_proposal(
        session: Session, proposal_id: str
    ) -> CompanionMemory | None:
        return session.execute(
            select(CompanionMemory).where(
                CompanionMemory.proposal_id == proposal_id
            )
        ).scalar_one_or_none()

    def _matching_edited_memory(
        self,
        session: Session,
        proposal: MemoryProposal,
        content: str,
        follow_up_at: datetime | None,
    ) -> CompanionMemory:
        existing = self._memory_for_proposal(session, proposal.id)
        if (
            proposal.status == "edited"
            and existing is not None
            and proposal.content == content
            and proposal.follow_up_at == follow_up_at
        ):
            return existing
        raise ProposalResolved("proposal_resolved")

    @staticmethod
    def _new_memory(proposal: MemoryProposal) -> CompanionMemory:
        return CompanionMemory(
            user_id=proposal.user_id,
            companion_id=proposal.companion_id,
            proposal_id=proposal.id,
            kind=proposal.kind,
            content=proposal.content,
            follow_up_at=proposal.follow_up_at,
            follow_up_status="pending" if proposal.follow_up_at else "none",
        )
