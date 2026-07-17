"""Voice-related skills."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.skills.base import Skill


class VoiceASRInput(BaseModel):
    audio_path: str = Field(..., min_length=1)


class VoiceTTSInput(BaseModel):
    text: str = Field(..., min_length=1)
    voice_id: str | None = Field(default=None, min_length=1)


class VoiceCloneInput(BaseModel):
    sample_paths: list[str] = Field(..., min_length=1)
    consent: dict[str, Any]


class VoiceASRSkill(Skill):
    name = "voice.asr"
    description = "Transcribe local voice input."
    input_schema = VoiceASRInput

    def __init__(self, asr_client: Any) -> None:
        self.asr_client = asr_client

    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        return {"text": self.asr_client.transcribe(input_data["audio_path"])}


class VoiceTTSSkill(Skill):
    name = "voice.tts"
    description = "Synthesize a local voice reply."
    input_schema = VoiceTTSInput

    def __init__(self, tts_client: Any) -> None:
        self.tts_client = tts_client

    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        return {
            "audio_path": self.tts_client.synthesize(
                input_data["text"],
                voice_id=input_data.get("voice_id"),
            )
        }


class VoiceCloneSkill(Skill):
    name = "voice.clone"
    description = "Create a local voice from authorized samples."
    input_schema = VoiceCloneInput

    def __init__(self, voice_clone_client: Any) -> None:
        self.voice_clone_client = voice_clone_client

    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        return {
            "voice": self.voice_clone_client.create_voice(
                input_data["sample_paths"],
                input_data["consent"],
            )
        }
