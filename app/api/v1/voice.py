"""Authenticated consumer voice routes."""

from __future__ import annotations

import mimetypes
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from app.agent.conversation_store import load_conversation
from app.api.v1.dependencies import (
    get_current_user,
    get_product_character_manager,
    get_product_orchestrator,
    get_product_settings,
)
from app.api.v1.schemas import (
    ConsumerVoiceChatResponse,
    VoiceProfilePublic,
    VoiceTTSJobCreate,
    VoiceTTSJobPublic,
)
from app.api.voice import (
    _parse_consent,
    _save_voice_samples,
    _transcribe_audio,
    save_uploaded_audio,
)
from app.characters.character_manager import CharacterManager
from app.voice.asr import create_asr_client
from app.voice.tts import create_tts_client
from app.voice.tts_jobs import TTSJob, TTSJobManager
from app.voice.voice_clone import VoiceCloneClient

router = APIRouter(prefix="/voice", tags=["voice"])


def get_tts_job_manager(request: Request) -> TTSJobManager:
    manager = getattr(request.app.state, "tts_job_manager", None)
    if manager is None:
        raise RuntimeError("TTS job manager is not initialized")
    return manager


def get_consumer_tts_client(request: Request) -> Any:
    client = getattr(request.app.state, "tts_client", None)
    return client if client is not None else create_tts_client(get_product_settings(request))


def get_consumer_asr_client(request: Request) -> Any:
    client = getattr(request.app.state, "asr_client", None)
    return client if client is not None else create_asr_client(get_product_settings(request))


def get_consumer_voice_clone_client(request: Request) -> Any:
    client = getattr(request.app.state, "voice_clone_client", None)
    return (
        client
        if client is not None
        else VoiceCloneClient(settings=get_product_settings(request))
    )


@router.post("/chat", response_model=ConsumerVoiceChatResponse)
async def voice_chat(
    character_id: str = Form(...),
    conversation_id: str | None = Form(default=None),
    audio_file: UploadFile = File(...),
    user: dict[str, Any] = Depends(get_current_user),
    manager: CharacterManager = Depends(get_product_character_manager),
    orchestrator: Any = Depends(get_product_orchestrator),
    asr_client: Any = Depends(get_consumer_asr_client),
) -> dict[str, Any]:
    try:
        manager.get_character_for_user(user["id"], character_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    if conversation_id:
        existing = load_conversation(conversation_id)
        if (
            existing is None
            or existing.get("user_id") != user["id"]
            or existing.get("character_id") != character_id
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation_id = f"conversation_{uuid4().hex}"

    audio_path: Path | None = None
    trace: list[dict[str, Any]] = []
    try:
        audio_path = await save_uploaded_audio(audio_file)
        user_text = _transcribe_audio(asr_client, audio_path, trace)
        result = await orchestrator.chat(
            user_id=user["id"],
            character_id=character_id,
            conversation_id=conversation_id,
            message=user_text,
        )
        trace.extend(result.get("trace", []))
        return {
            "conversation_id": conversation_id,
            "user_text": user_text,
            "reply_text": str(result["reply"]),
            "trace": trace,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Voice chat request failed") from exc
    finally:
        if audio_path is not None:
            audio_path.unlink(missing_ok=True)


@router.get("/profiles", response_model=list[VoiceProfilePublic])
def list_voice_profiles(
    user: dict[str, Any] = Depends(get_current_user),
    voice_clone_client: Any = Depends(get_consumer_voice_clone_client),
) -> list[dict[str, Any]]:
    return [
        _public_voice_profile(profile)
        for profile in voice_clone_client.list_voices(user["id"])
    ]


@router.post(
    "/profiles",
    response_model=VoiceProfilePublic,
    status_code=status.HTTP_201_CREATED,
)
async def create_voice_profile(
    consent: str = Form(...),
    files: list[UploadFile] = File(...),
    user: dict[str, Any] = Depends(get_current_user),
    voice_clone_client: Any = Depends(get_consumer_voice_clone_client),
) -> dict[str, Any]:
    upload_dir: Path | None = None
    try:
        consent_payload = _parse_consent(consent)
        consent_payload["user_id"] = user["id"]
        sample_paths = await _save_voice_samples(files)
        upload_dir = sample_paths[0].parent if sample_paths else None
        return _public_voice_profile(
            voice_clone_client.create_voice(
                [str(path) for path in sample_paths],
                consent_payload,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Voice sample upload failed") from exc
    finally:
        if upload_dir is not None and upload_dir.is_dir():
            shutil.rmtree(upload_dir)


@router.delete("/profiles/{voice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_voice_profile(
    voice_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    voice_clone_client: Any = Depends(get_consumer_voice_clone_client),
) -> Response:
    if not voice_clone_client.delete_voice_for_user(user["id"], voice_id):
        raise HTTPException(status_code=404, detail="Voice profile not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _public_voice_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        field: profile[field]
        for field in (
            "id",
            "display_name",
            "sample_count",
            "ai_synthesis_label",
            "created_at",
        )
    }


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
