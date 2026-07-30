"""ASR client adapters."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings


DEFAULT_ASR_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


class ASRClient:
    def transcribe(self, audio_path: str) -> str:
        raise NotImplementedError


class MockASRClient(ASRClient):
    def transcribe(self, audio_path: str) -> str:
        name = Path(audio_path).name or "audio"
        return f"Mock transcript from {name}"


class DashScopeASRClient(ASRClient):
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: Any | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = _required_api_key(settings)
        self.model = settings.asr_model.strip() or "qwen3-asr-flash"
        self.endpoint = _chat_completions_endpoint(settings.asr_base_url)
        self.http_client = http_client or httpx.Client()
        self.timeout = timeout

    def transcribe(self, audio_path: str) -> str:
        path = Path(audio_path)
        if not path.exists():
            raise ValueError(f"Audio file not found: {path.name}")

        response = self.http_client.post(
            self.endpoint,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {
                                    "data": _audio_data_url(path),
                                    "format": _audio_format(path),
                                },
                            }
                        ],
                    }
                ],
                "stream": False,
                "asr_options": {"enable_itn": False},
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return _asr_text(response.json())


def create_asr_client(settings: Settings) -> ASRClient:
    if not settings.voice_enabled:
        return MockASRClient()

    provider = settings.asr_provider.strip().lower()
    if provider == "mock":
        return MockASRClient()
    if provider == "dashscope":
        return DashScopeASRClient(settings)
    raise ValueError(f"Unsupported ASR provider: {settings.asr_provider}")


def _required_api_key(settings: Settings) -> str:
    api_key = settings.dashscope_api_key.strip() or settings.llm_api_key.strip()
    if not api_key:
        raise ValueError("dashscope_api_key must be configured")
    return api_key


def _chat_completions_endpoint(base_url: str) -> str:
    base = (base_url or DEFAULT_ASR_BASE_URL).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _audio_data_url(path: Path) -> str:
    mime_type = (
        "audio/wav"
        if path.suffix.lower() == ".wav"
        else mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    )
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _audio_format(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".")
    return suffix or "wav"


def _asr_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content.strip():
            return content.strip()

    output = payload.get("output")
    if isinstance(output, dict):
        text = output.get("text") or output.get("transcription")
        if isinstance(text, str) and text.strip():
            return text.strip()

    raise ValueError("ASR response does not contain transcript text")
