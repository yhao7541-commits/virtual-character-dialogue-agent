"""SQLite-backed post-reply job queue for the single-instance deployment."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4


class BackgroundJobStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    def enqueue(
        self,
        *,
        kind: str,
        payload: dict[str, Any],
        idempotency_key: str,
        max_attempts: int,
        available_at: datetime | None = None,
    ) -> str:
        if not kind.strip() or not idempotency_key.strip():
            raise ValueError("Job kind and idempotency key are required")
        if max_attempts <= 0:
            raise ValueError("Job max attempts must be positive")

        job_id = f"job_{uuid4().hex}"
        now = _now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO background_jobs (
                    id, kind, payload_json, idempotency_key, status, attempts,
                    max_attempts, available_at, locked_at, last_error,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 'queued', 0, ?, ?, NULL, NULL, ?, ?)
                """,
                (
                    job_id,
                    kind.strip(),
                    json.dumps(payload, ensure_ascii=False),
                    idempotency_key.strip(),
                    max_attempts,
                    _iso(available_at or now),
                    _iso(now),
                    _iso(now),
                ),
            )
            row = connection.execute(
                "SELECT id FROM background_jobs WHERE idempotency_key = ?",
                (idempotency_key.strip(),),
            ).fetchone()
        if row is None:
            raise RuntimeError("Background job enqueue failed")
        return str(row["id"])

    def claim_next(self) -> dict[str, Any] | None:
        now = _now()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT *
                FROM background_jobs
                WHERE status = 'queued'
                  AND available_at <= ?
                  AND attempts < max_attempts
                ORDER BY available_at ASC, created_at ASC, id ASC
                LIMIT 1
                """,
                (_iso(now),),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            connection.execute(
                """
                UPDATE background_jobs
                SET status = 'running',
                    attempts = attempts + 1,
                    locked_at = ?,
                    updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (_iso(now), _iso(now), row["id"]),
            )
            connection.commit()
        finally:
            connection.close()
        return self.get(str(row["id"]))

    def complete(self, job_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE background_jobs
                SET status = 'succeeded', locked_at = NULL, last_error = NULL, updated_at = ?
                WHERE id = ? AND status = 'running'
                """,
                (_iso(_now()), job_id),
            )

    def fail(self, job_id: str, error: str, *, retry_delay_seconds: int) -> None:
        if retry_delay_seconds < 0:
            raise ValueError("Retry delay cannot be negative")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT attempts, max_attempts FROM background_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if row is None:
                return
            terminal = int(row["attempts"]) >= int(row["max_attempts"])
            now = _now()
            connection.execute(
                """
                UPDATE background_jobs
                SET status = ?,
                    available_at = ?,
                    locked_at = NULL,
                    last_error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    "failed" if terminal else "queued",
                    _iso(now + timedelta(seconds=retry_delay_seconds)),
                    error[:2000],
                    _iso(now),
                    job_id,
                ),
            )

    def recover_running(self) -> int:
        now = _iso(_now())
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE background_jobs
                SET status = 'queued', locked_at = NULL, available_at = ?, updated_at = ?
                WHERE status = 'running' AND attempts < max_attempts
                """,
                (now, now),
            )
            connection.execute(
                """
                UPDATE background_jobs
                SET status = 'failed', locked_at = NULL, updated_at = ?
                WHERE status = 'running' AND attempts >= max_attempts
                """,
                (now,),
            )
        return cursor.rowcount

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM background_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
        return _job(row) if row is not None else None

    def stats(self) -> dict[str, int]:
        counts = {"queued": 0, "running": 0, "succeeded": 0, "failed": 0}
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM background_jobs GROUP BY status"
            ).fetchall()
        for row in rows:
            status = str(row["status"])
            if status in counts:
                counts[status] = int(row["total"])
        return counts

    def cleanup_finished(self, *, before: datetime) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM background_jobs
                WHERE status IN ('succeeded', 'failed') AND updated_at <= ?
                """,
                (_iso(before),),
            )
        return cursor.rowcount

    def delete_for_user(self, user_id: str) -> int:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, payload_json FROM background_jobs"
            ).fetchall()
            job_ids = []
            for row in rows:
                try:
                    payload = json.loads(row["payload_json"])
                except (TypeError, json.JSONDecodeError):
                    continue
                context = payload.get("context") if isinstance(payload, dict) else None
                if isinstance(context, dict) and context.get("user_id") == user_id:
                    job_ids.append(str(row["id"]))
            for job_id in job_ids:
                connection.execute(
                    "DELETE FROM background_jobs WHERE id = ?",
                    (job_id,),
                )
        return len(job_ids)

    def _connect(self) -> sqlite3.Connection:
        self._ensure_schema()
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.database_path, timeout=10)
            try:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS background_jobs (
                        id TEXT PRIMARY KEY,
                        kind TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL UNIQUE,
                        status TEXT NOT NULL
                            CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
                        attempts INTEGER NOT NULL,
                        max_attempts INTEGER NOT NULL,
                        available_at TEXT NOT NULL,
                        locked_at TEXT,
                        last_error TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_background_jobs_claim
                    ON background_jobs(status, available_at, created_at);
                    """
                )
                connection.execute("PRAGMA journal_mode = WAL")
                connection.commit()
            finally:
                connection.close()
            self._schema_ready = True


class PersistentPostReplyScheduler:
    def __init__(
        self,
        store: BackgroundJobStore,
        *,
        max_attempts: int,
        poll_interval_ms: int,
        retention_hours: int = 168,
    ) -> None:
        if max_attempts <= 0 or poll_interval_ms <= 0 or retention_hours <= 0:
            raise ValueError("Worker attempts, poll interval, and retention must be positive")
        self.store = store
        self.max_attempts = max_attempts
        self.poll_interval_seconds = poll_interval_ms / 1000
        self.retention_hours = retention_hours
        self._handler = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

    def set_handler(self, handler) -> None:
        self._handler = handler

    def schedule(self, func, *args: Any, **kwargs: Any) -> None:
        del func
        if len(args) < 4:
            raise ValueError("Post-reply job requires four positional arguments")
        context, reply, assistant_message_id, response_metadata = args[:4]
        if not isinstance(context, dict) or not isinstance(response_metadata, dict):
            raise ValueError("Post-reply job context and metadata must be dictionaries")
        if not isinstance(assistant_message_id, str) or not assistant_message_id:
            raise ValueError("Post-reply job requires an assistant message id")
        serialized_context = {
            field_name: context[field_name]
            for field_name in ("user_id", "character_id", "conversation_id", "message")
            if isinstance(context.get(field_name), str)
        }
        if len(serialized_context) != 4:
            raise ValueError("Post-reply job context is incomplete")

        self.store.enqueue(
            kind="post_reply",
            payload={
                "context": serialized_context,
                "reply": str(reply),
                "assistant_message_id": assistant_message_id,
                "response_metadata": response_metadata,
                "memory_enabled": bool(kwargs.get("memory_enabled", True)),
            },
            idempotency_key=f"post_reply:{assistant_message_id}",
            max_attempts=self.max_attempts,
        )
        self._wake_event.set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if self._handler is None:
            raise RuntimeError("Background job handler is not configured")
        self.store.cleanup_finished(
            before=_now() - timedelta(hours=self.retention_hours)
        )
        self.store.recover_running()
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="post-reply-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self, *, timeout_seconds: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=max(0.0, timeout_seconds))

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stats(self) -> dict[str, int]:
        return self.store.stats()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            job = self.store.claim_next()
            if job is None:
                self._wake_event.wait(self.poll_interval_seconds)
                self._wake_event.clear()
                continue
            try:
                self._handler(job["payload"])
            except Exception as exc:
                retry_delay = min(60, 2 ** max(job["attempts"] - 1, 0))
                self.store.fail(
                    job["id"],
                    f"{exc.__class__.__name__}: {exc}",
                    retry_delay_seconds=retry_delay,
                )
            else:
                self.store.complete(job["id"])


def _job(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "payload": json.loads(row["payload_json"]),
        "idempotency_key": row["idempotency_key"],
        "status": row["status"],
        "attempts": int(row["attempts"]),
        "max_attempts": int(row["max_attempts"]),
        "available_at": row["available_at"],
        "locked_at": row["locked_at"],
        "last_error": row["last_error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()
