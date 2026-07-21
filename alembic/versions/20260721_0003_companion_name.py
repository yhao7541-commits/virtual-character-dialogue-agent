"""Add a user-defined companion display name.

Revision ID: 20260721_0003_companion_name
Revises: 20260719_0002_companion_core
Create Date: 2026-07-21
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260721_0003_companion_name"
down_revision: str | None = "20260719_0002_companion_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("companion_name", sa.String(length=40), nullable=True),
    )
    users = sa.table(
        "users",
        sa.column("companion_name", sa.String(length=40)),
        sa.column("support_preference", sa.String(length=32)),
        sa.column("ai_disclosure_acknowledged_at", sa.DateTime(timezone=True)),
    )
    op.execute(
        users.update()
        .where(users.c.support_preference.is_not(None))
        .where(users.c.ai_disclosure_acknowledged_at.is_not(None))
        .values(companion_name="陪伴者")
    )


def downgrade() -> None:
    op.drop_column("users", "companion_name")
