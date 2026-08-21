from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent.conversation_store import upsert_conversation
from app.core.config import Settings
from app.main import create_app
from app.product.store import ProductStore
from app.voice.voice_clone import VoiceCloneClient


class FakeASRClient:
    def __init__(self, transcript: str = "voice hello") -> None:
        self.transcript = transcript
        self.saved_paths: list[str] = []

    def transcribe(self, audio_path: str) -> str:
        assert Path(audio_path).is_file()
        self.saved_paths.append(audio_path)
        return self.transcript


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


def _app(
    tmp_path: Path,
    *,
    orchestrator: FakeOrchestrator | None = None,
    asr_client: FakeASRClient | None = None,
) -> object:
    settings = Settings(
        app_env="test",
        registration_enabled=True,
        llm_provider="mock",
        rag_provider="existing",
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
    )
    return create_app(
        settings=settings,
        product_store=ProductStore(tmp_path / "app.db"),
        orchestrator=orchestrator,
        asr_client=asr_client,
        voice_clone_client=VoiceCloneClient(
            voices_dir=tmp_path / "voices",
            settings=settings,
        ),
    )


def _register(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse-123"},
    )
    assert response.status_code == 201
    return response.json()


def test_voice_chat_uses_authenticated_identity_and_removes_upload(tmp_path: Path) -> None:
    orchestrator = FakeOrchestrator()
    asr_client = FakeASRClient()

    with TestClient(
        _app(tmp_path, orchestrator=orchestrator, asr_client=asr_client)
    ) as client:
        user = _register(client, "voice@example.com")
        response = client.post(
            "/api/v1/voice/chat",
            data={
                "character_id": "character_001",
                "user_id": "attacker-controlled",
            },
            files={"audio_file": ("sample.wav", b"RIFFsample", "audio/wav")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_text"] == "voice hello"
    assert payload["reply_text"] == "reply to voice hello"
    assert payload["trace"][0]["skill"] == "voice.asr"
    assert orchestrator.calls[0]["user_id"] == user["id"]
    assert orchestrator.calls[0]["conversation_id"] == payload["conversation_id"]
    assert not Path(asr_client.saved_paths[0]).exists()


def test_voice_chat_requires_login_and_owned_character(tmp_path: Path) -> None:
    orchestrator = FakeOrchestrator()
    asr_client = FakeASRClient()

    with TestClient(
        _app(tmp_path, orchestrator=orchestrator, asr_client=asr_client)
    ) as client:
        unauthenticated = client.post(
            "/api/v1/voice/chat",
            data={"character_id": "character_001"},
            files={"audio_file": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
        _register(client, "voice@example.com")
        missing_character = client.post(
            "/api/v1/voice/chat",
            data={"character_id": "private_character_from_other_user"},
            files={"audio_file": ("sample.wav", b"RIFFsample", "audio/wav")},
        )

    assert unauthenticated.status_code == 401
    assert missing_character.status_code == 404
    assert orchestrator.calls == []


def test_voice_chat_rejects_another_users_conversation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    orchestrator = FakeOrchestrator()
    asr_client = FakeASRClient()
    app = _app(tmp_path, orchestrator=orchestrator, asr_client=asr_client)

    with TestClient(app) as owner, TestClient(app) as other:
        owner_user = _register(owner, "owner@example.com")
        _register(other, "other@example.com")
        upsert_conversation(
            "conversation_private",
            owner_user["id"],
            "character_001",
        )
        response = other.post(
            "/api/v1/voice/chat",
            data={
                "character_id": "character_001",
                "conversation_id": "conversation_private",
            },
            files={"audio_file": ("sample.wav", b"RIFFsample", "audio/wav")},
        )

    assert response.status_code == 404
    assert orchestrator.calls == []


def test_voice_profiles_are_private_and_hide_storage_details(tmp_path: Path) -> None:
    app = _app(tmp_path)

    with TestClient(app) as owner, TestClient(app) as other:
        _register(owner, "owner@example.com")
        _register(other, "other@example.com")
        created = owner.post(
            "/api/v1/voice/profiles",
            data={
                "user_id": "attacker-controlled",
                "consent": json.dumps(
                    {
                        "authorized": True,
                        "speaker": "self",
                        "description": "my own recorded voice",
                        "display_name": "My voice",
                        "ai_synthesis_acknowledged": True,
                    }
                ),
            },
            files={"files": ("sample.wav", b"RIFFsample", "audio/wav")},
        )

        assert created.status_code == 201
        profile = created.json()
        assert profile["display_name"] == "My voice"
        assert "user_id" not in profile
        assert "storage_path" not in profile
        assert owner.get("/api/v1/voice/profiles").json() == [profile]
        assert other.get("/api/v1/voice/profiles").json() == []
        assert (
            other.delete(f"/api/v1/voice/profiles/{profile['id']}").status_code
            == 404
        )
        assert (
            owner.delete(f"/api/v1/voice/profiles/{profile['id']}").status_code
            == 204
        )
        assert owner.get("/api/v1/voice/profiles").json() == []


def test_account_deletion_removes_owned_voice_profiles(tmp_path: Path) -> None:
    app = _app(tmp_path)

    with TestClient(app) as client:
        user = _register(client, "delete-profile@example.com")
        created = client.post(
            "/api/v1/voice/profiles",
            data={
                "consent": json.dumps(
                    {
                        "authorized": True,
                        "speaker": "self",
                        "description": "my own recorded voice",
                        "ai_synthesis_acknowledged": True,
                    }
                ),
            },
            files={"files": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
        assert created.status_code == 201
        user_voice_dir = tmp_path / "voices" / user["id"]
        assert user_voice_dir.is_dir()

        deleted = client.request(
            "DELETE",
            "/api/v1/account",
            json={"password": "correct-horse-123"},
        )

        assert deleted.status_code == 204
        assert not user_voice_dir.exists()
