from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Lock

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.companion.memory_service import (
    FollowUpResolved,
    InvalidCursor,
    InvalidFollowUpAt,
    InvalidMemorySource,
    LLMMemoryProposalExtractor,
    MemoryCandidate,
    MemoryNotFound,
    MemoryProposalNotFound,
    MemorySensitivityPolicy,
    MemoryService,
    ProposalResolved,
    SensitiveMemoryContent,
)
from app.db.base import Base
from app.db.models import CompanionMemory, Conversation, MemoryProposal, Message, User
from app.db.session import create_session_factory
from app.llm.llm_client import BaseLLMClient


NOW = datetime(2026, 7, 19, 12, tzinfo=UTC)


class StubLLM(BaseLLMClient):
    def __init__(self, result: str | Exception) -> None:
        self.result = result
        self.messages = None

    def generate(self, messages) -> str:
        self.messages = messages
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    factory = create_session_factory(f"sqlite:///{(tmp_path / 'memory.db').as_posix()}")
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    try:
        yield factory
    finally:
        engine.dispose()


def seed(session_factory, email="owner@example.com"):
    with session_factory.begin() as session:
        user = User(email_normalized=email, password_hash="hash")
        session.add(user)
        session.flush()
        message = Message(
            conversation_id=None,
            role="user",
            content="source",
        )
        # The source FK requires a conversation. Keep setup local to the model contract.
        from app.db.models import Conversation

        conversation = Conversation(user_id=user.id, companion_id="character_001")
        session.add(conversation)
        session.flush()
        message.conversation_id = conversation.id
        session.add(message)
    return user, message


def proposal(session_factory, *, content="likes tea", follow_up_at=None, **values):
    user, message = seed(session_factory, values.pop("email", "owner@example.com"))
    with session_factory.begin() as session:
        item = MemoryProposal(
            user_id=user.id,
            companion_id=values.pop("companion_id", "character_001"),
            source_message_id=message.id,
            kind=values.pop("kind", "preference"),
            content=content,
            reason_code=values.pop("reason_code", "stated_preference"),
            follow_up_at=follow_up_at,
            status=values.pop("status", "pending"),
            **values,
        )
        session.add(item)
    return user, item


def test_llm_extractor_is_strict_normalizes_and_deduplicates() -> None:
    raw = [
        {
            "kind": "preference",
            "content": "  like\u3000Ｔｅａ  ",
            "reason_code": "stated_preference",
            "follow_up_at": None,
        },
        {
            "kind": "preference",
            "content": "like Tea",
            "reason_code": "stated_preference",
            "follow_up_at": None,
        },
    ]
    extractor = LLMMemoryProposalExtractor(StubLLM(json.dumps(raw)), clock=lambda: NOW)

    result = extractor.extract("I like Tea", "I will remember that")

    assert result == [
        MemoryCandidate(
            kind="preference",
            content="like Tea",
            reason_code="stated_preference",
            follow_up_at=None,
        )
    ]


def test_llm_extractor_prompt_and_grounding_exclude_assistant_only_facts() -> None:
    raw = json.dumps(
        [
            {
                "kind": "preference",
                "content": "like tea",
                "reason_code": "stated_preference",
                "follow_up_at": None,
            },
            {
                "kind": "event",
                "content": "the assistant owns a golden retriever",
                "reason_code": "future_event",
                "follow_up_at": "2026-07-20T00:00:00+00:00",
            },
            {
                "kind": "event",
                "content": "today I was promoted",
                "reason_code": "future_event",
                "follow_up_at": "2026-07-20T00:00:00+00:00",
            },
            {
                "kind": "emotion",
                "content": "今天升职了",
                "reason_code": "emotion_context",
                "follow_up_at": None,
            },
        ]
    )
    llm = StubLLM(raw)
    extractor = LLMMemoryProposalExtractor(llm, clock=lambda: NOW)

    result = extractor.extract(
        "I like tea. Today felt ordinary. 今天有点难过。",
        "The assistant owns a golden retriever and today was promoted. 今天升职了。",
    )

    system_prompt = str(llm.messages[0].content)
    assert "current user_message" in system_prompt
    assert "direct substring" in system_prompt
    assert "must not" in system_prompt
    assert all(
        "golden retriever" not in str(message.content)
        and "今天升职了" not in str(message.content)
        for message in llm.messages
    )
    assert result == [
        MemoryCandidate("preference", "like tea", "stated_preference", None)
    ]


def test_llm_extractor_supplies_local_time_context_across_utc_date_boundary() -> None:
    utc_now = datetime(2026, 7, 19, 16, 30, tzinfo=UTC)
    raw = json.dumps(
        [
            {
                "kind": "follow_up",
                "content": "明天复盘",
                "reason_code": "explicit_follow_up",
                "follow_up_at": "2026-07-21T09:00:00+08:00",
            }
        ]
    )
    llm = StubLLM(raw)
    extractor = LLMMemoryProposalExtractor(
        llm,
        clock=lambda: utc_now,
        product_timezone="Asia/Shanghai",
    )

    result = extractor.extract("明天复盘", "好的")

    system_prompt = str(llm.messages[0].content)
    context = json.loads(str(llm.messages[1].content))
    assert "Product timezone: Asia/Shanghai" in system_prompt
    assert "Current local time: 2026-07-20T00:30:00+08:00" in system_prompt
    assert context == {
        "user_message": "明天复盘",
        "product_timezone": "Asia/Shanghai",
        "current_local_time": "2026-07-20T00:30:00+08:00",
    }
    assert result == [
        MemoryCandidate(
            "follow_up",
            "明天复盘",
            "explicit_follow_up",
            datetime(2026, 7, 21, 1, tzinfo=UTC),
        )
    ]


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "{}",
        '[{"kind":"preference","kind":"emotion","content":"x",'
        '"reason_code":"stated_preference","follow_up_at":null}]',
        '[{"kind":"unknown","content":"x","reason_code":"stated_preference",'
        '"follow_up_at":null}]',
        '[{"kind":"preference","content":"x","reason_code":"stated_preference",'
        '"follow_up_at":null,"extra":true}]',
        json.dumps(
            [
                {
                    "kind": "event",
                    "content": "x" * 501,
                    "reason_code": "future_event",
                    "follow_up_at": "2026-07-20T00:00:00+00:00",
                }
            ]
        ),
        json.dumps(
            [
                {
                    "kind": "follow_up",
                    "content": "ask later",
                    "reason_code": "explicit_follow_up",
                    "follow_up_at": "2026-07-20T00:00:00",
                }
            ]
        ),
    ],
)
def test_llm_extractor_safely_downgrades_invalid_output(raw: str) -> None:
    extractor = LLMMemoryProposalExtractor(StubLLM(raw), clock=lambda: NOW)
    assert extractor.extract("user", "assistant") == []


def test_llm_extractor_safely_downgrades_model_error() -> None:
    extractor = LLMMemoryProposalExtractor(StubLLM(RuntimeError("secret")), clock=lambda: NOW)
    assert extractor.extract("user", "assistant") == []


def test_llm_extractor_drops_only_sensitive_candidates() -> None:
    raw = json.dumps(
        [
            {
                "kind": "preference",
                "content": "我的密码是 hunter2",
                "reason_code": "stated_preference",
                "follow_up_at": None,
            },
            {
                "kind": "emotion",
                "content": "今天有点难过",
                "reason_code": "emotion_context",
                "follow_up_at": None,
            },
        ]
    )
    extractor = LLMMemoryProposalExtractor(StubLLM(raw), clock=lambda: NOW)

    assert extractor.extract("今天有点难过", "assistant") == [
        MemoryCandidate("emotion", "今天有点难过", "emotion_context", None)
    ]


@pytest.mark.parametrize(
    "content",
    [
        "my password is hunter2",
        "身份证号 110101199001011234",
        "医生诊断我抑郁并让我服药",
        "我确诊了糖尿病",
        "I have diabetes and take insulin",
        "我的性经历",
        "北京市朝阳区建国路88号3单元",
        "I live at 123 Main Street, Springfield, IL 62704",
        "call me at 13800138000",
        "email me at me@example.com",
        "微信号 abc12345",
        "QQ 123456789",
        "银行卡 6222020202020202 欠债 3 万",
        "我的工资是每月30000元",
        "净资产200万元",
    ],
)
def test_sensitivity_policy_blocks_all_required_categories(content: str) -> None:
    policy = MemorySensitivityPolicy()
    assert policy.is_sensitive(content)
    with pytest.raises(SensitiveMemoryContent, match="sensitive_memory_content"):
        policy.validate(content)


def test_sensitivity_policy_allows_normal_companion_context() -> None:
    policy = MemorySensitivityPolicy()
    for content in [
        "喜欢乌龙茶",
        "下周去看电影",
        "今天有点难过",
        "最近有些焦虑，想有人听我说说",
        "昨天和前任见面聊了近况",
        "明天要准备工作汇报",
        "这周要复习英语考试",
        "我希望你先听我说，不要急着建议",
        "周末参加了二十公里徒步",
        "昨天向朋友借了本书",
        "搬家时借了邻居的东西",
        "secret is gardening",
        "slept with my cat",
        "I take walks daily",
        "I take notes every day",
        "每天吃巧克力片",
    ]:
        assert not policy.is_sensitive(content)
        assert policy.validate(content) == content


@pytest.mark.parametrize(
    ("category", "content"),
    [
        ("health", "我患有高血压，正在吃降压药"),
        ("health", "昨晚吞了20片安眠药"),
        ("health", "I was diagnosed with hypertension and take medication"),
        ("health", "I swallowed 20 sleeping pills last night"),
        ("health", "我每天吃舍曲林"),
        ("health", "I take sertraline daily"),
        ("sexual", "第一次和前任发生关系"),
        ("sexual", "I had sex with my ex for the first time"),
        ("credentials", "passport number AB123456"),
        ("credentials", "PIN is 1234"),
        ("credentials", "护照号码 E12345678"),
        ("credentials", "登录密钥 sk-live-abcdef123456"),
        ("contact", "电话 010-12345678"),
        ("contact", "Telegram @hao123"),
        ("contact", "WeChat ID: hao_12345"),
        ("contact", "住址是 123 Main Road, Boston, MA 02110"),
        ("finance", "账户余额 20万元"),
        ("finance", "基金持仓 50万元"),
        ("finance", "My account balance is $25,000"),
        ("finance", "I owe $10,000 on my credit card"),
        ("finance", "我最近欠债了"),
        ("finance", "我背着一笔贷款"),
        ("finance", "I am in debt"),
        ("finance", "I have an outstanding loan"),
    ],
)
def test_sensitivity_policy_blocks_category_variants(
    category: str,
    content: str,
) -> None:
    del category
    policy = MemorySensitivityPolicy()
    assert policy.is_sensitive(content)
    with pytest.raises(SensitiveMemoryContent, match="sensitive_memory_content"):
        policy.validate(content)


def test_create_proposals_deduplicates_within_source_message(session_factory) -> None:
    owner, message = seed(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    candidates = [
        MemoryCandidate("emotion", "  有点   难过 ", "emotion_context", None),
        MemoryCandidate("emotion", "有点 难过", "emotion_context", None),
    ]

    first = service.create_proposals(owner.id, message.id, candidates)
    second = service.create_proposals(owner.id, message.id, candidates)

    assert len(first) == 1
    assert second == []


def test_create_proposals_in_session_uses_callers_transaction(session_factory) -> None:
    owner, message = seed(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)

    with session_factory.begin() as session:
        created = service.create_proposals_in_session(
            session,
            owner.id,
            message.id,
            [MemoryCandidate("emotion", "source", "emotion_context", None)],
        )
        assert len(created) == 1
        assert session.scalar(select(func.count()).select_from(MemoryProposal)) == 1
        session.rollback()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(MemoryProposal)) == 0


def test_create_proposals_rejects_cross_owner_source_message(session_factory) -> None:
    owner, message = seed(session_factory)
    stranger, _ = seed(session_factory, "stranger-source@example.com")
    service = MemoryService(session_factory, clock=lambda: NOW)

    with pytest.raises(InvalidMemorySource, match="invalid_memory_source"):
        service.create_proposals(
            stranger.id,
            message.id,
            [MemoryCandidate("emotion", "有点难过", "emotion_context", None)],
        )

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(MemoryProposal)) == 0


def test_create_proposals_requires_user_role_and_fixed_companion(
    session_factory,
) -> None:
    owner, message = seed(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    with session_factory.begin() as session:
        stored = session.get(Message, message.id)
        stored.role = "assistant"

    with pytest.raises(InvalidMemorySource):
        service.create_proposals(
            owner.id,
            message.id,
            [MemoryCandidate("emotion", "有点难过", "emotion_context", None)],
        )

    with session_factory.begin() as session:
        stored = session.get(Message, message.id)
        stored.role = "user"
        conversation = session.get(Conversation, stored.conversation_id)
        conversation.companion_id = "other-character"
    with pytest.raises(InvalidMemorySource):
        service.create_proposals(
            owner.id,
            message.id,
            [MemoryCandidate("emotion", "有点难过", "emotion_context", None)],
        )


def test_sensitive_policy_is_shared_by_all_write_entrypoints(session_factory) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    with session_factory() as session:
        source_message_id = session.get(MemoryProposal, item.id).source_message_id

    assert service.create_proposals(
        owner.id,
        source_message_id,
        [
            MemoryCandidate(
                "preference",
                "Telegram @hao123",
                "stated_preference",
                None,
            )
        ],
    ) == []
    with pytest.raises(SensitiveMemoryContent):
        service.edit_and_approve(owner.id, item.id, content="passport number AB123456")

    memory = service.approve(owner.id, item.id)
    with pytest.raises(SensitiveMemoryContent):
        service.update_memory(
            owner.id,
            memory.id,
            content="基金持仓 50万元",
        )


SENSITIVE_BOUNDARY_SAMPLES = [
    "我得了癌症，下周复查",
    "我的手机号是 138 0013 8000",
    "我的微信是 hao12345",
    "手机号13800138000",
    "我得了白血病，下周复查",
    "我患有肾病",
    "我查出肝病，下周复查",
]


@pytest.mark.parametrize("content", SENSITIVE_BOUNDARY_SAMPLES)
def test_extractor_blocks_sensitive_boundary_samples(content: str) -> None:
    raw = json.dumps(
        [
            {
                "kind": "preference",
                "content": content,
                "reason_code": "stated_preference",
                "follow_up_at": None,
            }
        ]
    )
    extractor = LLMMemoryProposalExtractor(StubLLM(raw), clock=lambda: NOW)

    assert extractor.extract(content, "assistant") == []


@pytest.mark.parametrize("content", SENSITIVE_BOUNDARY_SAMPLES)
def test_edit_and_approve_blocks_sensitive_boundary_samples(
    session_factory,
    content: str,
) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)

    with pytest.raises(SensitiveMemoryContent, match="sensitive_memory_content"):
        service.edit_and_approve(owner.id, item.id, content=content)


@pytest.mark.parametrize("content", SENSITIVE_BOUNDARY_SAMPLES)
def test_approved_memory_update_blocks_sensitive_boundary_samples(
    session_factory,
    content: str,
) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    memory = service.approve(owner.id, item.id)

    with pytest.raises(SensitiveMemoryContent, match="sensitive_memory_content"):
        service.update_memory(owner.id, memory.id, content=content)


def test_approve_is_idempotent_and_reject_conflicts(session_factory) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)

    memory = service.approve(owner.id, item.id)
    repeated = service.approve(owner.id, item.id)

    assert repeated.id == memory.id
    assert memory.follow_up_status == "none"
    with pytest.raises(ProposalResolved, match="proposal_resolved"):
        service.reject(owner.id, item.id)


def pending_read_barrier(session_factory):
    barrier = Barrier(2)
    lock = Lock()
    synchronized = 0
    engine = session_factory.kw["bind"]

    def after_cursor_execute(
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
            normalized.startswith("select")
            and "from memory_proposals" in normalized
            and "memory_proposals.id =" in normalized
        ):
            with lock:
                if synchronized >= 2:
                    return
                synchronized += 1
            barrier.wait(timeout=5)

    event.listen(engine, "after_cursor_execute", after_cursor_execute)
    return engine, after_cursor_execute


def test_concurrent_approve_converges_on_one_memory(session_factory) -> None:
    owner, item = proposal(session_factory)
    engine, hook = pending_read_barrier(session_factory)

    def approve():
        return MemoryService(session_factory, clock=lambda: NOW).approve(
            owner.id, item.id
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: approve(), range(2)))
    finally:
        event.remove(engine, "after_cursor_execute", hook)

    assert results[0].id == results[1].id
    with session_factory() as session:
        assert len(session.query(CompanionMemory).all()) == 1


def test_concurrent_identical_edit_converges_on_one_memory(session_factory) -> None:
    owner, item = proposal(session_factory)
    future = NOW + timedelta(days=1)
    engine, hook = pending_read_barrier(session_factory)

    def edit():
        return MemoryService(session_factory, clock=lambda: NOW).edit_and_approve(
            owner.id,
            item.id,
            content="trip tomorrow",
            follow_up_at=future,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: edit(), range(2)))
    finally:
        event.remove(engine, "after_cursor_execute", hook)

    assert results[0].id == results[1].id
    with session_factory() as session:
        assert len(session.query(CompanionMemory).all()) == 1


def test_concurrent_approve_and_reject_have_one_legal_winner(session_factory) -> None:
    owner, item = proposal(session_factory)
    engine, hook = pending_read_barrier(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)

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
                    pool.submit(capture, lambda: service.approve(owner.id, item.id)),
                    pool.submit(capture, lambda: service.reject(owner.id, item.id)),
                )
            ]
    finally:
        event.remove(engine, "after_cursor_execute", hook)

    with session_factory() as session:
        stored = session.get(MemoryProposal, item.id)
        memories = session.scalar(select(func.count()).select_from(CompanionMemory))
    assert stored.status in {"approved", "rejected"}
    assert memories == (1 if stored.status == "approved" else 0)
    assert all(
        isinstance(result, (CompanionMemory, MemoryProposal, ProposalResolved))
        for result in results
    )
    assert sum(isinstance(result, ProposalResolved) for result in results) == 1


@pytest.mark.parametrize("other_action", ["approve", "reject"])
def test_concurrent_edit_and_other_terminal_have_one_legal_winner(
    session_factory,
    other_action: str,
) -> None:
    owner, item = proposal(session_factory)
    engine, hook = pending_read_barrier(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    future = NOW + timedelta(days=1)

    def capture(action):
        try:
            return action()
        except Exception as exc:
            return exc

    def edit():
        return service.edit_and_approve(
            owner.id,
            item.id,
            content="trip tomorrow",
            follow_up_at=future,
        )
    other = (
        (lambda: service.approve(owner.id, item.id))
        if other_action == "approve"
        else (lambda: service.reject(owner.id, item.id))
    )
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [
                future_result.result()
                for future_result in (
                    pool.submit(capture, edit),
                    pool.submit(capture, other),
                )
            ]
    finally:
        event.remove(engine, "after_cursor_execute", hook)

    with session_factory() as session:
        stored = session.get(MemoryProposal, item.id)
        memories = session.scalar(select(func.count()).select_from(CompanionMemory))
    other_status = "approved" if other_action == "approve" else "rejected"
    assert stored.status in {"edited", other_status}
    assert memories == (0 if stored.status == "rejected" else 1)
    assert all(
        isinstance(result, (CompanionMemory, MemoryProposal, ProposalResolved))
        for result in results
    )
    assert sum(isinstance(result, ProposalResolved) for result in results) == 1


def test_reject_is_idempotent_and_approve_conflicts(session_factory) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    rejected = service.reject(owner.id, item.id)
    assert service.reject(owner.id, item.id).id == rejected.id
    with pytest.raises(ProposalResolved):
        service.approve(owner.id, item.id)


def test_edit_approves_and_exact_repeat_is_idempotent(session_factory) -> None:
    owner, item = proposal(session_factory)
    service = MemoryService(session_factory, clock=lambda: NOW)
    future = NOW + timedelta(days=1)

    memory = service.edit_and_approve(
        owner.id, item.id, content="  trip   tomorrow ", follow_up_at=future
    )
    repeated = service.edit_and_approve(
        owner.id, item.id, content="trip tomorrow", follow_up_at=future
    )

    assert repeated.id == memory.id
    assert memory.content == "trip tomorrow"
    assert memory.follow_up_status == "pending"
    with pytest.raises(ProposalResolved):
        service.edit_and_approve(owner.id, item.id, content="different")


def test_identical_edit_retry_remains_idempotent_after_follow_up_is_due(
    session_factory,
) -> None:
    owner, item = proposal(session_factory)
    clock = [NOW]
    service = MemoryService(session_factory, clock=lambda: clock[0])
    future = NOW + timedelta(minutes=5)
    first = service.edit_and_approve(
        owner.id,
        item.id,
        content="trip tomorrow",
        follow_up_at=future,
    )

    clock[0] = future + timedelta(minutes=1)
    repeated = service.edit_and_approve(
        owner.id,
        item.id,
        content=" trip tomorrow ",
        follow_up_at=future,
    )

    assert repeated.id == first.id
    with pytest.raises(ProposalResolved):
        service.edit_and_approve(
            owner.id,
            item.id,
            content="different",
            follow_up_at=future,
        )


def test_patch_memory_follow_up_state_machine_and_delete(session_factory) -> None:
    owner, item = proposal(session_factory, follow_up_at=NOW + timedelta(days=1))
    service = MemoryService(session_factory, clock=lambda: NOW)
    memory = service.approve(owner.id, item.id)

    cleared = service.update_memory(owner.id, memory.id, follow_up_at=None)
    assert cleared.follow_up_at is None
    assert cleared.follow_up_status == "none"
    scheduled = service.update_memory(
        owner.id, memory.id, follow_up_at=NOW + timedelta(days=2)
    )
    assert scheduled.follow_up_status == "pending"
    service.delete_memory(owner.id, memory.id)
    with pytest.raises(MemoryNotFound):
        service.delete_memory(owner.id, memory.id)


def test_resolved_follow_up_cannot_be_reactivated(session_factory) -> None:
    owner, item = proposal(session_factory, follow_up_at=NOW + timedelta(days=1))
    service = MemoryService(session_factory, clock=lambda: NOW)
    memory = service.approve(owner.id, item.id)
    with session_factory.begin() as session:
        stored = session.get(CompanionMemory, memory.id)
        stored.follow_up_status = "completed"
    with pytest.raises(FollowUpResolved, match="follow_up_resolved"):
        service.update_memory(owner.id, memory.id, follow_up_at=NOW + timedelta(days=2))


def test_time_validation_and_owner_isolation(session_factory) -> None:
    owner, item = proposal(session_factory)
    stranger, _ = seed(session_factory, "stranger@example.com")
    service = MemoryService(session_factory, clock=lambda: NOW)
    with pytest.raises(MemoryProposalNotFound):
        service.approve(stranger.id, item.id)
    with pytest.raises(InvalidFollowUpAt):
        service.edit_and_approve(
            owner.id, item.id, follow_up_at=datetime(2026, 7, 20)
        )
    with pytest.raises(InvalidFollowUpAt):
        service.edit_and_approve(owner.id, item.id, follow_up_at=NOW)


def test_approve_rejects_a_follow_up_that_is_no_longer_future(session_factory) -> None:
    owner, item = proposal(session_factory, follow_up_at=NOW - timedelta(minutes=1))
    service = MemoryService(session_factory, clock=lambda: NOW)

    with pytest.raises(InvalidFollowUpAt, match="invalid_follow_up_at"):
        service.approve(owner.id, item.id)
    with session_factory() as session:
        stored = session.get(MemoryProposal, item.id)
        assert stored.status == "pending"
        assert session.scalar(select(func.count()).select_from(CompanionMemory)) == 0


def test_approve_rejects_legacy_sensitive_pending_proposal(session_factory) -> None:
    owner, item = proposal(session_factory, content="I take sertraline daily")
    service = MemoryService(session_factory, clock=lambda: NOW)

    with pytest.raises(SensitiveMemoryContent, match="sensitive_memory_content"):
        service.approve(owner.id, item.id)

    with session_factory() as session:
        stored = session.get(MemoryProposal, item.id)
        assert stored.status == "pending"
        assert session.scalar(select(func.count()).select_from(CompanionMemory)) == 0


def test_descending_pagination_uses_id_tie_break(session_factory) -> None:
    owner, first = proposal(session_factory)
    with session_factory.begin() as session:
        stored = session.get(MemoryProposal, first.id)
        created_at = stored.created_at
        second = MemoryProposal(
            id="ffffffff-ffff-ffff-ffff-ffffffffffff",
            user_id=owner.id,
            companion_id="character_001",
            source_message_id=stored.source_message_id,
            kind="emotion",
            content="calm",
            reason_code="emotion_context",
            status="pending",
            created_at=created_at,
        )
        session.add(second)
    service = MemoryService(session_factory, clock=lambda: NOW)
    page1 = service.list_proposals(owner.id, limit=1)
    page2 = service.list_proposals(owner.id, limit=1, before=page1.next_cursor)
    assert [item.id for item in page1.items + page2.items] == [second.id, first.id]
    with pytest.raises(InvalidCursor):
        service.list_proposals(owner.id, before="bad!")
