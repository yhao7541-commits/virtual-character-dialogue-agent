"""Local authorized voice management."""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from app.core.config import Settings
from app.core.paths import data_dir, ensure_data_dirs, project_root

AI_SYNTHESIS_LABEL = "AI synthesized voice from locally authorized samples"
FORBIDDEN_CONSENT_DETAIL = (
    "Consent description cannot reference public figures, official characters, "
    "celebrities, or voice actors"
)

_FORBIDDEN_CONSENT_TERMS = (
    "official character",
    "celebrity",
    "famous",
    "public figure",
    "voice actor",
    "声优",
    "明星",
    "官方角色",
    "名人",
)


class VoiceCloneClient:
    def __init__(
        self,
        voices_dir: str | Path | None = None,
        *,
        settings: Settings | None = None,
        http_client: Any | None = None,
        timeout: float = 60.0,
    ) -> None:
        ensure_data_dirs()
        self.settings = settings or Settings()
        self.http_client = http_client or httpx.Client()
        self.timeout = timeout
        self.voices_dir = Path(voices_dir) if voices_dir is not None else data_dir() / "voices"
        self.voices_dir.mkdir(parents=True, exist_ok=True)

    def create_voice(self, sample_paths: list[str], consent: dict) -> dict:
        validate_voice_consent(consent)
        if not sample_paths:
            raise ValueError("At least one voice sample is required")

        user_id = _required_string(consent, "user_id")
        voice_id = f"voice_{uuid4().hex}"
        voice_dir = self.voices_dir / _safe_segment(user_id) / voice_id
        samples_dir = voice_dir / "samples"
        samples_dir.mkdir(parents=True, exist_ok=False)

        copied_samples = []
        for index, raw_path in enumerate(sample_paths, start=1):
            sample_path = Path(raw_path)
            if not sample_path.exists():
                raise ValueError(f"Voice sample not found: {sample_path.name}")
            suffix = sample_path.suffix or ".wav"
            target = samples_dir / f"sample_{index}{suffix}"
            shutil.copyfile(sample_path, target)
            copied_samples.append(target.name)

        provider_metadata = self._create_provider_voice(
            voice_dir,
            [samples_dir / name for name in copied_samples],
            consent,
        )
        metadata = {
            "id": voice_id,
            "user_id": user_id,
            "display_name": _display_name(consent),
            "sample_count": len(copied_samples),
            "ai_synthesis_label": AI_SYNTHESIS_LABEL,
            "created_at": datetime.now(UTC).isoformat(),
            "storage_path": _storage_path(voice_dir),
            **provider_metadata,
        }
        (voice_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return metadata

    def list_voices(self, user_id: str) -> list[dict]:
        user_dir = self.voices_dir / _safe_segment(user_id)
        if not user_dir.exists():
            return []

        voices = []
        for metadata_path in sorted(user_dir.glob("voice_*/metadata.json")):
            voices.append(json.loads(metadata_path.read_text(encoding="utf-8")))
        return voices

    def delete_voice(self, voice_id: str) -> bool:
        safe_voice_id = _safe_segment(voice_id)
        for voice_dir in self.voices_dir.glob(f"*/{safe_voice_id}"):
            if voice_dir.is_dir():
                shutil.rmtree(voice_dir)
                return True
        return False

    def delete_voice_for_user(self, user_id: str, voice_id: str) -> bool:
        voice_dir = self.voices_dir / _safe_segment(user_id) / _safe_segment(voice_id)
        if not voice_dir.is_dir():
            return False
        shutil.rmtree(voice_dir)
        return True

    def delete_voices_for_user(self, user_id: str) -> None:
        user_dir = self.voices_dir / _safe_segment(user_id)
        if user_dir.is_dir():
            shutil.rmtree(user_dir)

    def _create_provider_voice(
        self,
        voice_dir: Path,
        sample_paths: list[Path],
        consent: dict,
    ) -> dict[str, Any]:
        provider = self.settings.voice_clone_provider.strip().lower()
        if provider in {"", "local", "mock"}:
            return {"provider": "local"}
        if provider != "dashscope":
            raise ValueError(f"Unsupported voice clone provider: {self.settings.voice_clone_provider}")

        api_key = _required_api_key(self.settings)
        preferred_name = _preferred_voice_name(consent, voice_dir.name)
        response = self.http_client.post(
            self.settings.voice_clone_base_url.strip(),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "qwen-voice-enrollment",
                "input": {
                    "action": "create",
                    "target_model": self.settings.tts_clone_model,
                    "preferred_name": preferred_name,
                    "audio": {"data": _audio_data_url(sample_paths[0])},
                },
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        provider_voice_id = _provider_voice_id(payload)
        return {
            "provider": "dashscope",
            "provider_voice_id": provider_voice_id,
            "target_model": _provider_target_model(payload, self.settings.tts_clone_model),
            "provider_request_id": payload.get("request_id"),
        }


def validate_voice_consent(consent: dict) -> None:
    if not isinstance(consent, dict):
        raise ValueError("Voice consent is required")
    if consent.get("authorized") is not True:
        raise ValueError("Voice consent is required")
    if consent.get("ai_synthesis_acknowledged") is not True:
        raise ValueError("AI synthesis acknowledgement is required")

    text = " ".join(
        str(consent.get(field, ""))
        for field in ("speaker", "description", "display_name")
    ).casefold()
    if any(term in text for term in _FORBIDDEN_CONSENT_TERMS):
        raise ValueError(FORBIDDEN_CONSENT_DETAIL)


def _required_string(payload: dict, field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Voice consent requires {field_name}")
    return value.strip()


def _display_name(consent: dict) -> str:
    value = consent.get("display_name")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "Local voice"


def _safe_segment(value: str) -> str:
    segment = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_")
    if not segment:
        raise ValueError("Path segment cannot be empty")
    return segment


def _storage_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(project_root()).as_posix()
    except ValueError:
        try:
            return (Path("data") / resolved.relative_to(data_dir().resolve())).as_posix()
        except ValueError:
            return (Path("data") / Path(*resolved.parts[-3:])).as_posix()


def _required_api_key(settings: Settings) -> str:
    api_key = settings.dashscope_api_key.strip() or settings.llm_api_key.strip()
    if not api_key:
        raise ValueError("dashscope_api_key must be configured")
    return api_key


def _preferred_voice_name(consent: dict, fallback: str) -> str:
    source = _display_name(consent) or fallback
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", source.strip()).strip("_")
    return (value or fallback)[:24]


def _audio_data_url(path: Path) -> str:
    mime_type = (
        "audio/wav"
        if path.suffix.lower() == ".wav"
        else mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    )
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _provider_voice_id(payload: dict[str, Any]) -> str:
    output = payload.get("output")
    voice = output.get("voice") if isinstance(output, dict) else None
    if isinstance(voice, str) and voice.strip():
        return voice.strip()
    raise ValueError("Voice clone response does not contain provider voice id")


def _provider_target_model(payload: dict[str, Any], fallback: str) -> str:
    output = payload.get("output")
    target_model = output.get("target_model") if isinstance(output, dict) else None
    if isinstance(target_model, str) and target_model.strip():
        return target_model.strip()
    return fallback
