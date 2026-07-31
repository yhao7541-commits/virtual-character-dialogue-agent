"""Short-lived, user-owned TTS generation jobs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Any, Literal
from uuid import uuid4

TTSJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


@dataclass
class TTSJob:
    id: str
    user_id: str
    status: TTSJobStatus = "queued"
    audio_path: Path | None = None
    error: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task[None] | None = field(default=None, repr=False)


class TTSJobManager:
    """Own cancellable TTS tasks for the lifetime of one app process."""

    def __init__(self) -> None:
        self._jobs: dict[str, TTSJob] = {}
        self._lock = RLock()

    def create(
        self,
        *,
        user_id: str,
        text: str,
        voice_id: str | None,
        tts_client: Any,
    ) -> TTSJob:
        job = TTSJob(id=f"tts_{uuid4().hex}", user_id=user_id)
        with self._lock:
            self._jobs[job.id] = job
        job.task = asyncio.create_task(
            self._run(job, text=text, voice_id=voice_id, tts_client=tts_client)
        )
        return job

    def get(self, *, user_id: str, job_id: str) -> TTSJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job if job is not None and job.user_id == user_id else None

    def cancel(self, *, user_id: str, job_id: str) -> TTSJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.user_id != user_id:
                return None
            if job.status not in {"queued", "running"}:
                return job
            job.status = "cancelled"
            task = job.task
        if task is not None and not task.done():
            task.get_loop().call_soon_threadsafe(task.cancel)
        return job

    def shutdown(self) -> None:
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if job.status in {"queued", "running"}:
                self.cancel(user_id=job.user_id, job_id=job.id)

    def delete_for_user(self, user_id: str) -> None:
        with self._lock:
            jobs = [job for job in self._jobs.values() if job.user_id == user_id]
        for job in jobs:
            if job.status in {"queued", "running"}:
                self.cancel(user_id=user_id, job_id=job.id)
            if job.audio_path is not None:
                job.audio_path.unlink(missing_ok=True)
        with self._lock:
            for job in jobs:
                self._jobs.pop(job.id, None)

    @staticmethod
    def remove_orphaned_audio(output_dir: Path) -> None:
        if not output_dir.is_dir():
            return
        for path in output_dir.iterdir():
            if path.is_file():
                path.unlink()

    async def _run(
        self,
        job: TTSJob,
        *,
        text: str,
        voice_id: str | None,
        tts_client: Any,
    ) -> None:
        with self._lock:
            if job.status == "cancelled":
                return
            job.status = "running"
        started_at = perf_counter()
        try:
            synthesize_async = getattr(tts_client, "synthesize_async", None)
            if callable(synthesize_async):
                output = await synthesize_async(text, voice_id=voice_id)
            else:
                output = await asyncio.to_thread(
                    tts_client.synthesize,
                    text,
                    voice_id=voice_id,
                )
            audio_path = Path(output)
            with self._lock:
                if job.status == "cancelled":
                    audio_path.unlink(missing_ok=True)
                    return
                job.audio_path = audio_path
                job.trace = [
                    {
                        "skill": "voice.tts",
                        "status": "ok",
                        "latency_ms": int((perf_counter() - started_at) * 1000),
                        "summary": {
                            "file": audio_path.name,
                            "voice_id": voice_id,
                        },
                    }
                ]
                job.status = "completed"
        except asyncio.CancelledError:
            with self._lock:
                job.status = "cancelled"
            raise
        except Exception:
            with self._lock:
                if job.status != "cancelled":
                    job.status = "failed"
                    job.error = "语音生成失败，请稍后重试"
