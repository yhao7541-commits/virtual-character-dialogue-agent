from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.db.models import ChatRequest, CompanionMemory, MemoryProposal, Message


def constraint_names(model, constraint_type: type) -> set[str | None]:
    return {
        constraint.name
        for constraint in model.__table__.constraints
        if isinstance(constraint, constraint_type)
    }


def index_columns(model, index_name: str) -> list[str]:
    index = next(
        index
        for index in model.__table__.indexes
        if isinstance(index, Index) and index.name == index_name
    )
    return [column.name for column in index.columns]


def test_companion_core_models_expose_required_columns() -> None:
    assert ChatRequest.__table__.c.request_id is not None
    assert MemoryProposal.__table__.c.reason_code is not None
    assert CompanionMemory.__table__.c.follow_up_status is not None


def test_chat_requests_enforce_request_idempotency_and_enums() -> None:
    unique_constraints = [
        constraint
        for constraint in ChatRequest.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]

    assert any(
        [column.name for column in constraint.columns] == ["user_id", "request_id"]
        for constraint in unique_constraints
    )
    assert {
        "ck_chat_requests_support_mode_source",
        "ck_chat_requests_status",
    } <= constraint_names(ChatRequest, CheckConstraint)


def test_memory_proposals_enforce_kind_reason_sensitivity_and_status() -> None:
    assert {
        "ck_memory_proposals_kind",
        "ck_memory_proposals_reason_code",
        "ck_memory_proposals_sensitivity",
        "ck_memory_proposals_status",
    } <= constraint_names(MemoryProposal, CheckConstraint)


def test_companion_memories_enforce_proposal_uniqueness_and_enums() -> None:
    unique_constraints = [
        constraint
        for constraint in CompanionMemory.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]

    assert any(
        [column.name for column in constraint.columns] == ["proposal_id"]
        for constraint in unique_constraints
    )
    assert {
        "ck_companion_memories_kind",
        "ck_companion_memories_follow_up_status",
    } <= constraint_names(CompanionMemory, CheckConstraint)


def test_message_and_memory_pagination_indexes_are_stable() -> None:
    assert index_columns(
        Message,
        "ix_messages_conversation_created_id",
    ) == ["conversation_id", "created_at", "id"]
    assert index_columns(
        CompanionMemory,
        "ix_companion_memories_owner_companion_updated_id",
    ) == ["user_id", "companion_id", "updated_at", "id"]
