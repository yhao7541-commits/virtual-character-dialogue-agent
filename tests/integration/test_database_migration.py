from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base, UTCDateTime
from app.db.models import Conversation, User
from app.db.session import create_engine_from_url


REPO_ROOT = Path(__file__).resolve().parents[2]
BUSINESS_TABLES = {
    "users",
    "auth_sessions",
    "conversations",
    "messages",
    "chat_requests",
    "memory_proposals",
    "companion_memories",
}


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


def alembic_config() -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    return config


def assert_unique_index(
    inspector,
    table_name: str,
    index_name: str,
    column_names: list[str],
) -> None:
    indexes = {index["name"]: index for index in inspector.get_indexes(table_name)}

    assert indexes[index_name]["unique"] == 1
    assert indexes[index_name]["column_names"] == column_names


def assert_index(
    inspector,
    table_name: str,
    index_name: str,
    column_names: list[str],
) -> None:
    indexes = {index["name"]: index for index in inspector.get_indexes(table_name)}

    assert indexes[index_name]["column_names"] == column_names


def assert_unique_constraint(
    inspector,
    table_name: str,
    constraint_name: str,
    column_names: list[str],
) -> None:
    constraints = {
        constraint["name"]: constraint
        for constraint in inspector.get_unique_constraints(table_name)
    }

    assert constraints[constraint_name]["column_names"] == column_names


def assert_foreign_key(
    inspector,
    table_name: str,
    constrained_column: str,
    referred_table: str,
) -> None:
    foreign_keys = inspector.get_foreign_keys(table_name)

    assert any(
        foreign_key["constrained_columns"] == [constrained_column]
        and foreign_key["referred_table"] == referred_table
        and foreign_key["referred_columns"] == ["id"]
        for foreign_key in foreign_keys
    )


def assert_product_foundation_schema(database_url: str) -> None:
    engine = create_engine_from_url(database_url)
    inspector = inspect(engine)

    assert set(inspector.get_table_names()) == BUSINESS_TABLES | {"alembic_version"}
    assert_unique_index(
        inspector,
        "users",
        "ix_users_email_normalized",
        ["email_normalized"],
    )
    assert_unique_index(
        inspector,
        "auth_sessions",
        "ix_auth_sessions_token_hash",
        ["token_hash"],
    )
    assert_unique_index(
        inspector,
        "conversations",
        "uq_conversations_active_owner_companion",
        ["user_id", "companion_id"],
    )
    assert_index(
        inspector,
        "messages",
        "ix_messages_conversation_created_id",
        ["conversation_id", "created_at", "id"],
    )
    assert_index(
        inspector,
        "companion_memories",
        "ix_companion_memories_owner_companion_updated_id",
        ["user_id", "companion_id", "updated_at", "id"],
    )
    assert_unique_constraint(
        inspector,
        "chat_requests",
        "uq_chat_requests_user_request",
        ["user_id", "request_id"],
    )
    assert_unique_constraint(
        inspector,
        "companion_memories",
        "uq_companion_memories_proposal_id",
        ["proposal_id"],
    )
    assert_foreign_key(inspector, "auth_sessions", "user_id", "users")
    assert_foreign_key(inspector, "conversations", "user_id", "users")
    assert_foreign_key(inspector, "messages", "conversation_id", "conversations")
    assert_foreign_key(inspector, "chat_requests", "user_id", "users")
    assert_foreign_key(
        inspector,
        "chat_requests",
        "conversation_id",
        "conversations",
    )
    assert_foreign_key(inspector, "chat_requests", "user_message_id", "messages")
    assert_foreign_key(
        inspector,
        "chat_requests",
        "assistant_message_id",
        "messages",
    )
    assert_foreign_key(inspector, "memory_proposals", "user_id", "users")
    assert_foreign_key(
        inspector,
        "memory_proposals",
        "source_message_id",
        "messages",
    )
    assert_foreign_key(inspector, "companion_memories", "user_id", "users")
    assert_foreign_key(
        inspector,
        "companion_memories",
        "proposal_id",
        "memory_proposals",
    )

    check_constraints = {
        constraint["name"]
        for table_name in BUSINESS_TABLES
        for constraint in inspector.get_check_constraints(table_name)
    }
    assert {
        "ck_users_support_preference",
        "ck_conversations_status",
        "ck_messages_response_source",
        "ck_chat_requests_support_mode_source",
        "ck_chat_requests_status",
        "ck_memory_proposals_kind",
        "ck_memory_proposals_reason_code",
        "ck_memory_proposals_sensitivity",
        "ck_memory_proposals_status",
        "ck_companion_memories_kind",
        "ck_companion_memories_follow_up_status",
    } <= check_constraints
    engine.dispose()


def test_alembic_upgrade_downgrade_upgrade_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = sqlite_url(tmp_path / "migration" / "foundation.db")
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = alembic_config()

    command.upgrade(config, "head")
    assert_product_foundation_schema(database_url)

    command.downgrade(config, "base")
    downgraded_engine = create_engine_from_url(database_url)
    assert not BUSINESS_TABLES.intersection(inspect(downgraded_engine).get_table_names())
    downgraded_engine.dispose()

    command.upgrade(config, "head")
    assert_product_foundation_schema(database_url)


def test_companion_name_migration_backfills_completed_onboarding_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = sqlite_url(tmp_path / "companion-name.db")
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = alembic_config()
    command.upgrade(config, "20260719_0002_companion_core")
    engine = create_engine_from_url(database_url)

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users "
                "(id, email_normalized, password_hash, support_preference, "
                "ai_disclosure_acknowledged_at) VALUES "
                "('completed', 'completed@example.com', 'hash', 'listen', "
                "'2026-07-21 00:00:00'), "
                "('incomplete', 'incomplete@example.com', 'hash', 'listen', NULL)"
            )
        )
    engine.dispose()

    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    assert "companion_name" in {
        column["name"] for column in inspect(engine).get_columns("users")
    }
    with engine.connect() as connection:
        migrated_names = dict(
            connection.execute(
                text("SELECT id, companion_name FROM users ORDER BY id")
            ).all()
        )
    assert migrated_names == {"completed": "陪伴者", "incomplete": None}
    engine.dispose()

    command.downgrade(config, "20260719_0002_companion_core")
    engine = create_engine_from_url(database_url)
    assert "companion_name" not in {
        column["name"] for column in inspect(engine).get_columns("users")
    }
    engine.dispose()

    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    with engine.begin() as connection:
        migrated_names = dict(
            connection.execute(
                text("SELECT id, companion_name FROM users ORDER BY id")
            ).all()
        )
        connection.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) "
                "VALUES ('fresh', 'fresh@example.com', 'hash')"
            )
        )
        fresh_name = connection.execute(
            text("SELECT companion_name FROM users WHERE id = 'fresh'")
        ).scalar_one()
    assert migrated_names == {"completed": "陪伴者", "incomplete": None}
    assert fresh_name is None
    engine.dispose()


def test_alembic_upgrade_accepts_percent_encoded_database_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_path = tmp_path / "encoded%40database.db"
    database_url = sqlite_url(database_path)
    monkeypatch.setenv("DATABASE_URL", database_url)

    command.upgrade(alembic_config(), "head")

    assert database_path.is_file()
    assert not (tmp_path / "encoded%%40database.db").exists()
    assert_product_foundation_schema(database_url)


def test_migrated_database_enforces_one_active_conversation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = sqlite_url(tmp_path / "active-constraint.db")
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(alembic_config(), "head")
    engine = create_engine_from_url(database_url)

    with Session(engine) as session:
        user = User(email_normalized="owner@example.com", password_hash="hash")
        session.add(user)
        session.commit()
        session.add(Conversation(user_id=user.id, companion_id="companion_001"))
        session.commit()
        session.add(Conversation(user_id=user.id, companion_id="companion_001"))

        with pytest.raises(IntegrityError):
            session.commit()

        session.rollback()
        session.add(
            Conversation(
                user_id=user.id,
                companion_id="companion_001",
                status="archived",
            )
        )
        session.commit()

    engine.dispose()


def test_migrated_schema_matches_model_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = sqlite_url(tmp_path / "schema-consistency.db")
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(alembic_config(), "head")
    engine = create_engine_from_url(database_url)

    with engine.connect() as connection:
        migration_context = MigrationContext.configure(
            connection,
            opts={"compare_server_default": True},
        )
        differences = compare_metadata(migration_context, Base.metadata)

    engine.dispose()
    assert differences == []


def test_product_schema_compiles_for_postgresql() -> None:
    dialect = postgresql.dialect()

    assert set(Base.metadata.tables) == BUSINESS_TABLES
    for table in Base.metadata.sorted_tables:
        table_ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in table_ddl
        utc_column_count = sum(
            isinstance(column.type, UTCDateTime) for column in table.columns
        )
        assert table_ddl.count("TIMESTAMP WITH TIME ZONE") == utc_column_count
        for index in table.indexes:
            assert "CREATE" in str(CreateIndex(index).compile(dialect=dialect))

    partial_index = next(
        index
        for index in Conversation.__table__.indexes
        if index.name == "uq_conversations_active_owner_companion"
    )
    partial_index_ddl = str(CreateIndex(partial_index).compile(dialect=dialect))

    assert "CREATE UNIQUE INDEX" in partial_index_ddl
    assert "WHERE status = 'active'" in partial_index_ddl
