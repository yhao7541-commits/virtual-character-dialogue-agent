"""Create the commercial companion core tables.

Revision ID: 20260719_0002_companion_core
Revises: 20260717_0001
Create Date: 2026-07-19
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260719_0002_companion_core"
down_revision: str | None = "20260717_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_messages_conversation_created_id",
        "messages",
        ["conversation_id", "created_at", "id"],
        unique=False,
    )

    op.create_table(
        "chat_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("support_mode_source", sa.String(length=32), nullable=False),
        sa.Column("user_message_id", sa.String(length=36), nullable=True),
        sa.Column("assistant_message_id", sa.String(length=36), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'in_progress'"),
            nullable=False,
        ),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "support_mode_source IN "
            "('request_override', 'explicit_text', 'inferred', "
            "'preference_fallback', 'error_fallback')",
            name="ck_chat_requests_support_mode_source",
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'succeeded', 'failed')",
            name="ck_chat_requests_status",
        ),
        sa.ForeignKeyConstraint(["assistant_message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["user_message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "request_id",
            name="uq_chat_requests_user_request",
        ),
    )

    op.create_table(
        "memory_proposals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("companion_id", sa.String(length=128), nullable=False),
        sa.Column("source_message_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=False),
        sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "sensitivity",
            sa.String(length=16),
            server_default=sa.text("'normal'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('event', 'emotion', 'preference', 'follow_up')",
            name="ck_memory_proposals_kind",
        ),
        sa.CheckConstraint(
            "reason_code IN "
            "('future_event', 'stated_preference', 'explicit_follow_up', "
            "'emotion_context')",
            name="ck_memory_proposals_reason_code",
        ),
        sa.CheckConstraint(
            "sensitivity = 'normal'",
            name="ck_memory_proposals_sensitivity",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'edited')",
            name="ck_memory_proposals_status",
        ),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "companion_memories",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("companion_id", sa.String(length=128), nullable=False),
        sa.Column("proposal_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "follow_up_status",
            sa.String(length=16),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column("follow_up_shown_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("follow_up_resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('event', 'emotion', 'preference', 'follow_up')",
            name="ck_companion_memories_kind",
        ),
        sa.CheckConstraint(
            "follow_up_status IN "
            "('none', 'pending', 'shown', 'dismissed', 'completed')",
            name="ck_companion_memories_follow_up_status",
        ),
        sa.ForeignKeyConstraint(["proposal_id"], ["memory_proposals.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "proposal_id",
            name="uq_companion_memories_proposal_id",
        ),
    )
    op.create_index(
        "ix_companion_memories_owner_companion_updated_id",
        "companion_memories",
        ["user_id", "companion_id", "updated_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_companion_memories_owner_companion_updated_id",
        table_name="companion_memories",
    )
    op.drop_table("companion_memories")
    op.drop_table("memory_proposals")
    op.drop_table("chat_requests")
    op.drop_index(
        "ix_messages_conversation_created_id",
        table_name="messages",
    )
