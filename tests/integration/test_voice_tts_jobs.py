from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.product.store import ProductStore


class ImmediateAsyncTTSClient:
    def __init__(self, audio_path: Path) -> None:
        self.audio_path = audio_path
        self.calls: list[dict[str, str | None]] = []

    async def synthesize_async(self, text: str, voice_id: str | None = None) -> str:
        self.calls.append({"text": text, "voice_id": voice_id})
        self.audio_path.write_bytes(b"RIFFasync")
        return str(self.audio_path)


class SlowAsyncTTSClient:
    def __init__(self) -> None:
        self.started = Event()
        self.cancelled = Event()

    async def synthesize_async(self, text: str, voice_id: str | None = None) -> str:
        self.started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        raise AssertionError("slow synthesis should be cancelled")


def _app(tmp_path: Path, tts_client) -> object:
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
    )
    return create_app(
        settings=settings,
        product_store=ProductStore(tmp_path / "app.db"),
        tts_client=tts_client,
    )


def _register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse-123"},
    )
    assert response.status_code == 201


def _wait_for_status(client: TestClient, job_id: str, status: str) -> dict:
    deadline = monotonic() + 2
    while monotonic() < deadline:
        response = client.get(f"/api/v1/voice/tts-jobs/{job_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] == status:
            return payload
        sleep(0.01)
    raise AssertionError(f"TTS job did not reach {status}")


def test_authenticated_tts_job_completes_and_serves_owned_audio(tmp_path: Path) -> None:
    tts_client = ImmediateAsyncTTSClient(tmp_path / "reply.wav")

    with TestClient(_app(tmp_path, tts_client)) as client:
        _register(client, "voice@example.com")
        created = client.post(
            "/api/v1/voice/tts-jobs",
            json={"text": "给我播放这句话", "voice_id": "voice_local"},
        )

        assert created.status_code == 202
        job = _wait_for_status(client, created.json()["job_id"], "completed")
        assert job["audio_url"].endswith(f"/{job['job_id']}/audio")
        assert job["trace"][-1]["skill"] == "voice.tts"
        assert tts_client.calls == [{"text": "给我播放这句话", "voice_id": "voice_local"}]

        audio = client.get(job["audio_url"])
        assert audio.status_code == 200
        assert audio.content == b"RIFFasync"


def test_tts_job_cancel_interrupts_running_backend_generation(tmp_path: Path) -> None:
    tts_client = SlowAsyncTTSClient()

    with TestClient(_app(tmp_path, tts_client)) as client:
        _register(client, "cancel@example.com")
        created = client.post(
            "/api/v1/voice/tts-jobs",
            json={"text": "这条语音需要取消"},
        )
        job_id = created.json()["job_id"]
        assert tts_client.started.wait(timeout=1)

        cancelled = client.delete(f"/api/v1/voice/tts-jobs/{job_id}")

        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert tts_client.cancelled.wait(timeout=1)
        assert client.get(f"/api/v1/voice/tts-jobs/{job_id}").json()["status"] == "cancelled"


def test_tts_jobs_are_isolated_by_authenticated_user(tmp_path: Path) -> None:
    tts_client = SlowAsyncTTSClient()
    app = _app(tmp_path, tts_client)

    with TestClient(app) as owner, TestClient(app) as other:
        _register(owner, "owner@example.com")
        _register(other, "other@example.com")
        created = owner.post(
            "/api/v1/voice/tts-jobs",
            json={"text": "只有创建者能控制"},
        )
        job_id = created.json()["job_id"]

        assert other.get(f"/api/v1/voice/tts-jobs/{job_id}").status_code == 404
        assert other.delete(f"/api/v1/voice/tts-jobs/{job_id}").status_code == 404
        assert owner.delete(f"/api/v1/voice/tts-jobs/{job_id}").status_code == 200


def test_account_deletion_removes_completed_tts_audio(tmp_path: Path) -> None:
    audio_path = tmp_path / "reply.wav"
    tts_client = ImmediateAsyncTTSClient(audio_path)

    with TestClient(_app(tmp_path, tts_client)) as client:
        _register(client, "delete-voice@example.com")
        created = client.post(
            "/api/v1/voice/tts-jobs",
            json={"text": "temporary audio"},
        )
        _wait_for_status(client, created.json()["job_id"], "completed")
        assert audio_path.is_file()

        deleted = client.request(
            "DELETE",
            "/api/v1/account",
            json={"password": "correct-horse-123"},
        )

        assert deleted.status_code == 204
        assert not audio_path.exists()


def test_app_startup_removes_orphaned_tts_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    output_dir = tmp_path / "data" / "audio_outputs"
    output_dir.mkdir(parents=True)
    orphan = output_dir / "orphan.wav"
    orphan.write_bytes(b"RIFForphan")

    with TestClient(_app(tmp_path, ImmediateAsyncTTSClient(tmp_path / "reply.wav"))):
        assert not orphan.exists()
