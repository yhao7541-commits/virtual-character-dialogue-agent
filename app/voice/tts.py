"""TTS client adapters."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from typing import Any
from urllib.parse import urlparse
import wave
from pathlib import Path
from uuid import uuid4

import httpx

from app.core.config import Settings
from app.core.paths import data_dir, ensure_data_dirs


class TTSClient:
    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        raise NotImplementedError

    async def synthesize_async(self, text: str, voice_id: str | None = None) -> str:
        return await asyncio.to_thread(self.synthesize, text, voice_id)


class MockTTSClient(TTSClient):
    def __init__(self, output_dir: str | Path | None = None) -> None:
        ensure_data_dirs()
        self.output_dir = Path(output_dir) if output_dir is not None else data_dir() / "audio_outputs"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        label = _safe_label(voice_id or "mock_voice")
        path = self.output_dir / f"{label}_{uuid4().hex}.wav"
        _write_silence_wav(path)
        return str(path)


class DashScopeTTSClient(TTSClient):
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: Any | None = None,
        output_dir: str | Path | None = None,
        timeout: float = 60.0,
    ) -> None:
        ensure_data_dirs()
        self.settings = settings
        self.api_key = _required_api_key(settings)
        self.endpoint = settings.tts_base_url.strip()
        self.http_client = http_client or httpx.Client()
        self.output_dir = Path(output_dir) if output_dir is not None else data_dir() / "audio_outputs"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        text = _required_text(text)
        model, voice = self._resolve_voice(voice_id)
        response = self.http_client.post(
            self.endpoint,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "input": {
                    "text": text,
                    "voice": voice,
                    "language_type": self.settings.tts_language_type,
                },
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        audio_url = _audio_url(payload)
        audio_bytes = self._download_audio(audio_url) if audio_url else _audio_data(payload)
        if not audio_bytes:
            raise ValueError("TTS response does not contain audio")

        extension = _audio_extension(audio_url) if audio_url else ".wav"
        path = self.output_dir / f"{_safe_label(voice)}_{uuid4().hex}{extension}"
        path.write_bytes(audio_bytes)
        return str(path)

    async def synthesize_async(self, text: str, voice_id: str | None = None) -> str:
        text = _required_text(text)
        model, voice = self._resolve_voice(voice_id)
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "input": {
                        "text": text,
                        "voice": voice,
                        "language_type": self.settings.tts_language_type,
                    },
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
            audio_url = _audio_url(payload)
            if audio_url:
                audio_response = await client.get(audio_url, timeout=self.timeout)
                audio_response.raise_for_status()
                audio_bytes = audio_response.content
            else:
                audio_bytes = _audio_data(payload)
        if not audio_bytes:
            raise ValueError("TTS response does not contain audio")

        extension = _audio_extension(audio_url) if audio_url else ".wav"
        path = self.output_dir / f"{_safe_label(voice)}_{uuid4().hex}{extension}"
        path.write_bytes(audio_bytes)
        return str(path)

    def _resolve_voice(self, voice_id: str | None) -> tuple[str, str]:
        metadata = _load_voice_metadata(voice_id)
        if metadata and metadata.get("provider_voice_id"):
            model = str(metadata.get("target_model") or self.settings.tts_clone_model)
            return model, str(metadata["provider_voice_id"])

        voice = voice_id.strip() if isinstance(voice_id, str) and voice_id.strip() else self.settings.tts_voice
        model = self.settings.tts_model
        if voice.startswith("qwen-tts-vc-"):
            model = self.settings.tts_clone_model
        return model, voice

    def _download_audio(self, url: str) -> bytes:
        response = self.http_client.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.content


def create_tts_client(settings: Settings) -> TTSClient:
    if not settings.voice_enabled:
        return MockTTSClient()

    provider = settings.tts_provider.strip().lower()
    if provider == "mock":
        return MockTTSClient()
    if provider == "dashscope":
        return DashScopeTTSClient(settings)
    raise ValueError(f"Unsupported TTS provider: {settings.tts_provider}")


def _safe_label(value: str) -> str:
    label = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
    return label or "mock_voice"


def _write_silence_wav(path: Path) -> None:
    sample_rate = 16_000
    frame_count = sample_rate // 4
    silence = b"\x00\x00" * frame_count

    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(silence)


def _required_api_key(settings: Settings) -> str:
    api_key = settings.dashscope_api_key.strip() or settings.llm_api_key.strip()
    if not api_key:
        raise ValueError("dashscope_api_key must be configured")
    return api_key


def _required_text(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("TTS text must be a non-empty string")
    return text.strip()


def _load_voice_metadata(voice_id: str | None) -> dict[str, Any] | None:
    if not isinstance(voice_id, str) or not voice_id.strip():
        return None
    safe_voice_id = _safe_label(voice_id)
    for metadata_path in (data_dir() / "voices").glob(f"*/{safe_voice_id}/metadata.json"):
        return json.loads(metadata_path.read_text(encoding="utf-8"))
    return None


def _audio_url(payload: dict[str, Any]) -> str:
    output = payload.get("output")
    if isinstance(output, dict):
        audio = output.get("audio")
        if isinstance(audio, dict) and isinstance(audio.get("url"), str):
            return audio["url"]
        if isinstance(output.get("audio_url"), str):
            return output["audio_url"]
    return ""


def _audio_data(payload: dict[str, Any]) -> bytes:
    output = payload.get("output")
    audio = output.get("audio") if isinstance(output, dict) else None
    data = audio.get("data") if isinstance(audio, dict) else None
    if isinstance(data, str) and data.strip():
        return base64.b64decode(data)
    return b""


def _audio_extension(url: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in {".wav", ".mp3", ".m4a", ".ogg"}:
        return suffix
    return ".wav"
