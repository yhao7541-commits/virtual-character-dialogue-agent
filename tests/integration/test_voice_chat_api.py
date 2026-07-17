from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.api.schemas import VoiceChatResponse
from app.main import create_app


class FakeASRClient:
    def __init__(self, transcript: str = "voice hello") -> None:
        self.transcript = transcript
        self.saved_paths: list[str] = []

    def transcribe(self, audio_path: str) -> str:
        assert Path(audio_path).exists()
        self.saved_paths.append(audio_path)
        return self.transcript


class FailingASRClient:
    def transcribe(self, audio_path: str) -> str:
        raise RuntimeError("asr unavailable")


class FakeTTSClient:
    def __init__(self, audio_path: Path) -> None:
        self.audio_path = audio_path
        self.calls: list[dict[str, str | None]] = []

    def synthesize(self, text: str, voice_id: str | None = None) -> str:
        self.calls.append({"text": text, "voice_id": voice_id})
        self.audio_path.write_bytes(b"RIFFfake")
        return str(self.audio_path)


class FakeOrchestrator:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    async def chat(
        self,
        *,
        user_id: str,
        character_id: str,
        conversation_id: str,
        message: str,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "user_id": user_id,
                "character_id": character_id,
                "conversation_id": conversation_id,
                "message": message,
            }
        )
        return {
            "reply": f"reply to {message}",
            "rag_used": False,
            "rag_chunks": [],
            "memory_updates": {},
            "trace": [
                {
                    "skill": "llm.generate",
                    "status": "ok",
                    "latency_ms": 1,
                    "summary": {},
                }
            ],
        }


def test_voice_chat_transcribes_audio_runs_chat_and_returns_synthesized_audio(
    tmp_path: Path,
) -> None:
    asr_client = FakeASRClient()
    tts_client = FakeTTSClient(tmp_path / "reply.wav")
    orchestrator = FakeOrchestrator()
    app = create_app(
        orchestrator=orchestrator,
        asr_client=asr_client,
        tts_client=tts_client,
    )
    client = TestClient(app)

    response = client.post(
        "/api/voice-chat",
        data={
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_voice",
            "voice_id": "voice_local",
        },
        files={"audio_file": ("sample.wav", b"RIFFsample", "audio/wav")},
    )

    assert response.status_code == 200
    payload = VoiceChatResponse.model_validate(response.json())
    assert payload.user_text == "voice hello"
    assert payload.reply_text == "reply to voice hello"
    assert payload.audio_url == "/api/voice-audio/reply.wav"
    assert payload.trace[0].skill == "voice.asr"
    assert payload.trace[-1].skill == "voice.tts"
    assert orchestrator.calls == [
        {
            "user_id": "local_user",
            "character_id": "character_001",
            "conversation_id": "conversation_voice",
            "message": "voice hello",
        }
    ]
    assert tts_client.calls == [{"text": "reply to voice hello", "voice_id": "voice_local"}]
    assert Path(asr_client.saved_paths[0]).name.startswith("sample_")


def test_voice_tts_synthesizes_text_with_selected_voice(tmp_path: Path) -> None:
    tts_client = FakeTTSClient(tmp_path / "reply.wav")
    app = create_app(tts_client=tts_client)
    client = TestClient(app)

    response = client.post(
        "/api/voice-tts",
        data={
            "text": "这是一条助手回复",
            "voice_id": "voice_local",
        },
    )

    assert response.status_code == 200
    assert response.json()["audio_url"] == "/api/voice-audio/reply.wav"
    assert response.json()["trace"][-1]["skill"] == "voice.tts"
    assert tts_client.calls == [{"text": "这是一条助手回复", "voice_id": "voice_local"}]


def test_voice_chat_asr_failure_does_not_call_text_orchestrator(tmp_path: Path) -> None:
    orchestrator = FakeOrchestrator()
    app = create_app(
        orchestrator=orchestrator,
        asr_client=FailingASRClient(),
        tts_client=FakeTTSClient(tmp_path / "reply.wav"),
    )
    client = TestClient(app)

    response = client.post(
        "/api/voice-chat",
        data={"user_id": "local_user", "character_id": "character_001"},
        files={"audio_file": ("broken.wav", b"RIFFsample", "audio/wav")},
    )

    assert response.status_code == 500
    assert response.json() == {"detail": "Voice chat request failed"}
    assert orchestrator.calls == []
