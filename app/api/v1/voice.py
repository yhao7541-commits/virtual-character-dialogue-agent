"""Authenticated, cancellable TTS generation routes."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse

from app.api.v1.dependencies import get_current_user, get_product_settings
from app.api.v1.schemas import VoiceTTSJobCreate, VoiceTTSJobPublic
from app.voice.tts import create_tts_client
from app.voice.tts_jobs import TTSJob, TTSJobManager

router = APIRouter(prefix="/voice", tags=["voice"])


def get_tts_job_manager(request: Request) -> TTSJobManager:
    manager = getattr(request.app.state, "tts_job_manager", None)
    if manager is None:
        raise RuntimeError("TTS job manager is not initialized")
    return manager


def get_consumer_tts_client(request: Request) -> Any:
    client = getattr(request.app.state, "tts_client", None)
    return client if client is not None else create_tts_client(get_product_settings(request))


@router.post(
    "/tts-jobs",
    response_model=VoiceTTSJobPublic,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_tts_job(
    payload: VoiceTTSJobCreate,
    user: dict[str, Any] = Depends(get_current_user),
    manager: TTSJobManager = Depends(get_tts_job_manager),
    tts_client: Any = Depends(get_consumer_tts_client),
) -> dict[str, Any]:
    job = manager.create(
        user_id=user["id"],
        text=payload.text.strip(),
        voice_id=payload.voice_id,
        tts_client=tts_client,
    )
    return _public_job(job)


@router.get("/tts-jobs/{job_id}", response_model=VoiceTTSJobPublic)
async def get_tts_job(
    job_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    manager: TTSJobManager = Depends(get_tts_job_manager),
) -> dict[str, Any]:
    return _public_job(_owned_job(manager, user["id"], job_id))


@router.delete("/tts-jobs/{job_id}", response_model=VoiceTTSJobPublic)
async def cancel_tts_job(
    job_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    manager: TTSJobManager = Depends(get_tts_job_manager),
) -> dict[str, Any]:
    job = manager.cancel(user_id=user["id"], job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Voice generation job not found")
    return _public_job(job)


@router.get("/tts-jobs/{job_id}/audio")
async def get_tts_audio(
    job_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    manager: TTSJobManager = Depends(get_tts_job_manager),
) -> FileResponse:
    job = _owned_job(manager, user["id"], job_id)
    if job.status != "completed" or job.audio_path is None or not job.audio_path.is_file():
        raise HTTPException(status_code=409, detail="Voice audio is not ready")
    media_type = _audio_media_type(job.audio_path)
    return FileResponse(job.audio_path, media_type=media_type)


def _owned_job(manager: TTSJobManager, user_id: str, job_id: str) -> TTSJob:
    job = manager.get(user_id=user_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Voice generation job not found")
    return job


def _public_job(job: TTSJob) -> dict[str, Any]:
    audio_url = (
        f"/api/v1/voice/tts-jobs/{job.id}/audio"
        if job.status == "completed" and job.audio_path is not None
        else None
    )
    return {
        "job_id": job.id,
        "status": job.status,
        "audio_url": audio_url,
        "error": job.error,
        "trace": job.trace,
    }


def _audio_media_type(path: Path) -> str:
    if path.suffix.lower() == ".wav":
        return "audio/wav"
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"
