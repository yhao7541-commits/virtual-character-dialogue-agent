from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

from app.product.background_jobs import BackgroundJobStore, PersistentPostReplyScheduler


def test_background_job_enqueue_is_idempotent(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    payload = {"conversation_id": "conversation_001"}

    first_id = store.enqueue(
        kind="post_reply",
        payload=payload,
        idempotency_key="post_reply:message_001",
        max_attempts=3,
    )
    second_id = store.enqueue(
        kind="post_reply",
        payload=payload,
        idempotency_key="post_reply:message_001",
        max_attempts=3,
    )

    assert first_id == second_id
    assert store.stats()["queued"] == 1


def test_background_job_retries_then_completes(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    job_id = store.enqueue(
        kind="post_reply",
        payload={"conversation_id": "conversation_001"},
        idempotency_key="post_reply:message_001",
        max_attempts=2,
    )

    first_attempt = store.claim_next()
    assert first_attempt is not None
    assert first_attempt["id"] == job_id
    assert first_attempt["attempts"] == 1

    store.fail(job_id, "temporary failure", retry_delay_seconds=0)
    assert store.stats()["queued"] == 1

    second_attempt = store.claim_next()
    assert second_attempt is not None
    assert second_attempt["attempts"] == 2
    store.complete(job_id)

    assert store.stats() == {
        "queued": 0,
        "running": 0,
        "succeeded": 1,
        "failed": 0,
    }


def test_background_job_recovers_interrupted_running_work(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    store.enqueue(
        kind="post_reply",
        payload={"conversation_id": "conversation_001"},
        idempotency_key="post_reply:message_001",
        max_attempts=3,
    )
    claimed = store.claim_next()
    assert claimed is not None

    assert store.recover_running() == 1
    recovered = store.claim_next()

    assert recovered is not None
    assert recovered["attempts"] == 2


def test_background_job_does_not_claim_future_retry(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    store.enqueue(
        kind="post_reply",
        payload={"conversation_id": "conversation_001"},
        idempotency_key="post_reply:message_001",
        max_attempts=3,
        available_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    assert store.claim_next() is None


def test_background_job_cleanup_only_removes_finished_work(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    finished_id = store.enqueue(
        kind="post_reply",
        payload={"conversation_id": "conversation_001"},
        idempotency_key="post_reply:finished",
        max_attempts=1,
    )
    queued_id = store.enqueue(
        kind="post_reply",
        payload={"conversation_id": "conversation_002"},
        idempotency_key="post_reply:queued",
        max_attempts=1,
    )
    claimed = store.claim_next()
    assert claimed is not None and claimed["id"] == finished_id
    store.complete(finished_id)

    removed = store.cleanup_finished(before=datetime.now(UTC) + timedelta(seconds=1))

    assert removed == 1
    assert store.get(finished_id) is None
    assert store.get(queued_id) is not None


def test_background_job_user_cleanup_preserves_other_users(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    target_id = store.enqueue(
        kind="post_reply",
        payload={"context": {"user_id": "user_target"}},
        idempotency_key="post_reply:target",
        max_attempts=1,
    )
    other_id = store.enqueue(
        kind="post_reply",
        payload={"context": {"user_id": "user_other"}},
        idempotency_key="post_reply:other",
        max_attempts=1,
    )

    assert store.delete_for_user("user_target") == 1
    assert store.get(target_id) is None
    assert store.get(other_id) is not None


def test_persistent_scheduler_executes_serialized_post_reply_job(tmp_path: Path) -> None:
    store = BackgroundJobStore(tmp_path / "jobs.db")
    scheduler = PersistentPostReplyScheduler(
        store,
        max_attempts=3,
        poll_interval_ms=10,
    )
    completed = Event()
    seen_payloads = []

    def handler(payload) -> None:
        seen_payloads.append(payload)
        completed.set()

    scheduler.set_handler(handler)
    scheduler.start()
    try:
        scheduler.schedule(
            lambda: None,
            {
                "user_id": "user_001",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "hello",
            },
            "reply",
            "message_001",
            {"trace": []},
            memory_enabled=True,
            memory_llm_client=object(),
        )
        assert completed.wait(timeout=2)
    finally:
        scheduler.stop()

    assert seen_payloads == [
        {
            "context": {
                "user_id": "user_001",
                "character_id": "character_001",
                "conversation_id": "conversation_001",
                "message": "hello",
            },
            "reply": "reply",
            "assistant_message_id": "message_001",
            "response_metadata": {"trace": []},
            "memory_enabled": True,
        }
    ]
    assert scheduler.stats()["succeeded"] == 1
