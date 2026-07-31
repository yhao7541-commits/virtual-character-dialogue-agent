import asyncio
from pathlib import Path

import pytest

from app.core.config import Settings
from app.skills.voice_skills import VoiceCloneSkill
from app.voice.voice_clone import (
    VoiceCloneClient,
    validate_voice_consent,
)


def test_voice_metadata_path_supports_external_data_volume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "mounted-data"
    monkeypatch.setenv("APP_DATA_DIR", str(data_root))
    sample = tmp_path / "sample.wav"
    sample.write_bytes(b"RIFFsample")
    client = VoiceCloneClient(voices_dir=data_root / "voices")

    voice = client.create_voice(
        [str(sample)],
        {
            "user_id": "user_1",
            "authorized": True,
            "speaker": "self",
            "description": "my own voice",
            "ai_synthesis_acknowledged": True,
        },
    )

    assert voice["storage_path"].startswith("data/voices/")


def consent_payload(**overrides) -> dict:
    payload = {
        "authorized": True,
        "user_id": "local_user",
        "speaker": "self",
        "description": "my own recorded voice",
        "display_name": "Local voice",
        "ai_synthesis_acknowledged": True,
    }
    payload.update(overrides)
    return payload


class FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self.payload


class RecordingHTTPClient:
    def __init__(self, response: FakeHTTPResponse) -> None:
        self.response = response
        self.posts: list[dict] = []

    def post(self, url: str, *, headers: dict, json: dict, timeout: float) -> FakeHTTPResponse:
        self.posts.append(
            {
                "url": url,
                "headers": headers,
                "json": json,
                "timeout": timeout,
            }
        )
        return self.response


def test_voice_clone_client_creates_lists_and_deletes_local_voice(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    sample = tmp_path / "sample.wav"
    sample.write_bytes(b"RIFFsample")
    client = VoiceCloneClient()

    voice = client.create_voice([str(sample)], consent_payload())

    voice_dir = tmp_path / voice["storage_path"]
    assert voice["id"].startswith("voice_")
    assert voice["user_id"] == "local_user"
    assert voice["sample_count"] == 1
    assert voice["ai_synthesis_label"] == "AI synthesized voice from locally authorized samples"
    assert voice_dir.is_dir()
    assert (voice_dir / "metadata.json").exists()
    assert list((voice_dir / "samples").glob("*.wav"))
    assert client.list_voices("local_user") == [voice]

    assert client.delete_voice(voice["id"]) is True
    assert client.list_voices("local_user") == []
    assert client.delete_voice(voice["id"]) is False


def test_voice_clone_client_records_dashscope_provider_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "app.voice.voice_clone.mimetypes.guess_type",
        lambda _name: ("audio/x-wav", None),
    )
    sample = tmp_path / "sample.wav"
    sample.write_bytes(b"RIFFsample")
    http_client = RecordingHTTPClient(
        FakeHTTPResponse(
            {
                "output": {
                    "voice": "qwen-tts-vc-local-user",
                    "target_model": "qwen3-tts-vc-2026-01-22",
                },
                "request_id": "req_123",
            }
        )
    )
    client = VoiceCloneClient(
        settings=Settings(
            voice_clone_provider="dashscope",
            dashscope_api_key="secret",
            tts_clone_model="qwen3-tts-vc-2026-01-22",
        ),
        http_client=http_client,
    )

    voice = client.create_voice([str(sample)], consent_payload(display_name="My Voice"))

    assert voice["provider"] == "dashscope"
    assert voice["provider_voice_id"] == "qwen-tts-vc-local-user"
    assert voice["target_model"] == "qwen3-tts-vc-2026-01-22"
    assert voice["provider_request_id"] == "req_123"
    assert (tmp_path / voice["storage_path"] / "metadata.json").exists()
    payload = http_client.posts[0]["json"]
    assert http_client.posts[0]["headers"]["Authorization"] == "Bearer secret"
    assert payload["model"] == "qwen-voice-enrollment"
    assert payload["input"]["target_model"] == "qwen3-tts-vc-2026-01-22"
    assert payload["input"]["preferred_name"].startswith("My_Voice")
    assert payload["input"]["audio"]["data"].startswith("data:audio/wav;base64,")


def test_validate_voice_consent_rejects_missing_authorization() -> None:
    with pytest.raises(ValueError, match="Voice consent is required"):
        validate_voice_consent(consent_payload(authorized=False))


def test_validate_voice_consent_rejects_public_figure_or_actor_description() -> None:
    with pytest.raises(ValueError, match="public figures"):
        validate_voice_consent(
            consent_payload(
                speaker="official character",
                description="sample from a celebrity voice actor",
            )
        )


def test_voice_clone_skill_creates_voice() -> None:
    class FakeVoiceCloneClient:
        def create_voice(self, sample_paths: list[str], consent: dict) -> dict:
            return {
                "id": "voice_fake",
                "sample_count": len(sample_paths),
                "display_name": consent["display_name"],
            }

    skill = VoiceCloneSkill(FakeVoiceCloneClient())

    result = asyncio.run(
        skill.run(
            {
                "sample_paths": ["sample.wav"],
                "consent": consent_payload(display_name="Skill voice"),
            }
        )
    )

    assert result == {
        "voice": {
            "id": "voice_fake",
            "sample_count": 1,
            "display_name": "Skill voice",
        }
    }
