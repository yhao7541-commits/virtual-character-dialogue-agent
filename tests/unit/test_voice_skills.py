import asyncio
from pathlib import Path

from app.skills.registry import build_default_registry
from app.skills.voice_skills import VoiceASRSkill, VoiceTTSSkill


class FakeASRClient:
    def transcribe(self, audio_path: str) -> str:
        return f"text from {Path(audio_path).name}"


class FakeTTSClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, str | None]] = []

    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        self.calls.append({"text": text, "voice_id": voice_id})
        return "data/audio_outputs/reply.wav"


def test_voice_asr_skill_returns_transcript() -> None:
    skill = VoiceASRSkill(FakeASRClient())

    result = asyncio.run(skill.run({"audio_path": "uploads/input.wav"}))

    assert result == {"text": "text from input.wav"}


def test_voice_tts_skill_returns_audio_path() -> None:
    client = FakeTTSClient()
    skill = VoiceTTSSkill(client)

    result = asyncio.run(skill.run({"text": "hello", "voice_id": "voice_local"}))

    assert result == {"audio_path": "data/audio_outputs/reply.wav"}
    assert client.calls == [{"text": "hello", "voice_id": "voice_local"}]


def test_default_registry_adds_voice_skills_when_clients_are_provided() -> None:
    registry = build_default_registry(
        {
            "asr_client": FakeASRClient(),
            "tts_client": FakeTTSClient(),
        }
    )

    skill_names = [skill["name"] for skill in registry.list_skills()]

    assert "voice.asr" in skill_names
    assert "voice.tts" in skill_names
