"""Voice chat API endpoints."""

from __future__ import annotations

import json
import re
from pathlib import Path
from time import perf_counter
from typing import Any, Protocol
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.api.chat import ChatOrchestrator, get_orchestrator, resolve_conversation_id
from app.api.schemas import ChatRequest, VoiceChatResponse, VoiceTTSResponse
from app.core.config import get_settings
from app.core.paths import data_dir
from app.voice.asr import create_asr_client
from app.voice.tts import create_tts_client
from app.voice.voice_clone import VoiceCloneClient

router = APIRouter()


class ASRLike(Protocol):
    def transcribe(self, audio_path: str) -> str:
        """Transcribe an uploaded audio file."""


class TTSLike(Protocol):
    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        """Synthesize assistant text to audio."""


class VoiceCloneLike(Protocol):
    def create_voice(self, sample_paths: list[str], consent: dict) -> dict:
        """Create a local voice from authorized samples."""

    def list_voices(self, user_id: str) -> list[dict]:
        """List local voices for a user."""

    def delete_voice(self, voice_id: str) -> bool:
        """Delete a local voice."""


def get_asr_client(request: Request) -> ASRLike:
    client = getattr(request.app.state, "asr_client", None)
    if client is not None:
        return client
    return create_asr_client(get_settings())


def get_tts_client(request: Request) -> TTSLike:
    client = getattr(request.app.state, "tts_client", None)
    if client is not None:
        return client
    return create_tts_client(get_settings())


def get_voice_clone_client(request: Request) -> VoiceCloneLike:
    client = getattr(request.app.state, "voice_clone_client", None)
    if client is not None:
        return client
    return VoiceCloneClient(settings=get_settings())


@router.post("/voice-chat", response_model=VoiceChatResponse)
async def voice_chat(
    user_id: str = Form(...),
    character_id: str = Form(...),
    conversation_id: str | None = Form(default=None),
    voice_id: str | None = Form(default=None),
    audio_file: UploadFile = File(...),
    orchestrator: ChatOrchestrator = Depends(get_orchestrator),
    asr_client: ASRLike = Depends(get_asr_client),
    tts_client: TTSLike = Depends(get_tts_client),
) -> dict[str, Any]:
    trace: list[dict[str, Any]] = []
    try:
        audio_path = await save_uploaded_audio(audio_file)
        user_text = _transcribe_audio(asr_client, audio_path, trace)
        chat_request = ChatRequest(
            user_id=user_id,
            character_id=character_id,
            conversation_id=conversation_id,
            message=user_text,
        )
        resolved_conversation_id = resolve_conversation_id(chat_request)
        chat_response = await orchestrator.chat(
            user_id=chat_request.user_id,
            character_id=chat_request.character_id,
            conversation_id=resolved_conversation_id,
            message=chat_request.message,
        )
        reply_text = str(chat_response["reply"])
        trace.extend(chat_response.get("trace", []))
        audio_output_path = _synthesize_reply(tts_client, reply_text, voice_id, trace)
        return VoiceChatResponse(
            conversation_id=resolved_conversation_id,
            user_text=user_text,
            reply_text=reply_text,
            audio_url=_audio_url(audio_output_path),
            trace=trace,
        ).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Voice chat request failed") from exc


@router.post("/voice-tts", response_model=VoiceTTSResponse)
async def voice_tts(
    text: str = Form(...),
    voice_id: str | None = Form(default=None),
    tts_client: TTSLike = Depends(get_tts_client),
) -> dict[str, Any]:
    trace: list[dict[str, Any]] = []
    try:
        reply_text = text.strip()
        if not reply_text:
            raise ValueError("TTS text must not be empty")
        audio_output_path = _synthesize_reply(tts_client, reply_text, voice_id, trace)
        return VoiceTTSResponse(
            audio_url=_audio_url(audio_output_path),
            trace=trace,
        ).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Voice TTS request failed") from exc


@router.post("/voices")
async def upload_voice_sample(
    user_id: str = Form(...),
    consent: str = Form(...),
    files: list[UploadFile] = File(...),
    voice_clone_client: VoiceCloneLike = Depends(get_voice_clone_client),
) -> dict[str, Any]:
    try:
        consent_payload = _parse_consent(consent)
        consent_payload["user_id"] = user_id
        sample_paths = await _save_voice_samples(files)
        return voice_clone_client.create_voice(
            [str(path) for path in sample_paths],
            consent_payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Voice sample upload failed") from exc


@router.get("/voices")
def list_voices(
    user_id: str,
    voice_clone_client: VoiceCloneLike = Depends(get_voice_clone_client),
) -> list[dict]:
    return voice_clone_client.list_voices(user_id)


@router.delete("/voices/{voice_id}")
def delete_voice(
    voice_id: str,
    voice_clone_client: VoiceCloneLike = Depends(get_voice_clone_client),
) -> dict[str, bool]:
    return {"deleted": voice_clone_client.delete_voice(voice_id)}


async def save_uploaded_audio(audio_file: UploadFile) -> Path:
    upload_dir = data_dir() / "audio_inputs"
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(audio_file.filename or "audio.wav").suffix or ".wav"
    stem = _safe_stem(Path(audio_file.filename or "audio").stem)
    path = upload_dir / f"{stem}_{uuid4().hex}{suffix}"
    path.write_bytes(await audio_file.read())
    return path


async def _save_voice_samples(files: list[UploadFile]) -> list[Path]:
    upload_dir = data_dir() / "voices" / "_uploads" / uuid4().hex
    upload_dir.mkdir(parents=True, exist_ok=True)
    sample_paths = []
    for index, upload in enumerate(files, start=1):
        suffix = Path(upload.filename or "sample.wav").suffix or ".wav"
        stem = _safe_stem(Path(upload.filename or f"sample_{index}").stem)
        path = upload_dir / f"{stem}_{index}{suffix}"
        path.write_bytes(await upload.read())
        sample_paths.append(path)
    return sample_paths


@router.get("/voice-audio/{file_name}")
def get_voice_audio(file_name: str) -> FileResponse:
    if Path(file_name).name != file_name:
        raise HTTPException(status_code=404, detail="Audio file not found")

    path = data_dir() / "audio_outputs" / file_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found")

    return FileResponse(path)


def _transcribe_audio(asr_client: ASRLike, audio_path: Path, trace: list[dict[str, Any]]) -> str:
    started_at = perf_counter()
    text = asr_client.transcribe(str(audio_path)).strip()
    if not text:
        raise ValueError("ASR returned empty text")
    trace.append(
        {
            "skill": "voice.asr",
            "status": "ok",
            "latency_ms": int((perf_counter() - started_at) * 1000),
            "summary": {"file": audio_path.name},
        }
    )
    return text


def _synthesize_reply(
    tts_client: TTSLike,
    reply_text: str,
    voice_id: str | None,
    trace: list[dict[str, Any]],
) -> Path:
    started_at = perf_counter()
    audio_path = Path(tts_client.synthesize(reply_text, voice_id=voice_id))
    trace.append(
        {
            "skill": "voice.tts",
            "status": "ok",
            "latency_ms": int((perf_counter() - started_at) * 1000),
            "summary": {"file": audio_path.name, "voice_id": voice_id},
        }
    )
    return audio_path


def _audio_url(audio_path: Path) -> str:
    return f"/api/voice-audio/{audio_path.name}"


def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
    return stem or "audio"


def _parse_consent(consent: str) -> dict[str, Any]:
    try:
        payload = json.loads(consent)
    except json.JSONDecodeError as exc:
        raise ValueError("Voice consent must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("Voice consent must be an object")
    return payload
