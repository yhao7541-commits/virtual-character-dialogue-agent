import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def test_voice_sample_upload_requires_explicit_authorization(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app())

    response = client.post(
        "/api/voices",
        data={
            "user_id": "local_user",
            "consent": json.dumps(
                {
                    "authorized": False,
                    "speaker": "self",
                    "description": "my own voice",
                    "ai_synthesis_acknowledged": True,
                }
            ),
        },
        files={"files": ("sample.wav", b"RIFFsample", "audio/wav")},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Voice consent is required"}


def test_voice_sample_upload_rejects_unlicensed_public_figure_or_actor_description(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app())

    response = client.post(
        "/api/voices",
        data={
            "user_id": "local_user",
            "consent": json.dumps(
                {
                    "authorized": True,
                    "speaker": "voice actor",
                    "description": "authorized sample from a famous voice actor",
                    "ai_synthesis_acknowledged": True,
                }
            ),
        },
        files={"files": ("sample.wav", b"RIFFsample", "audio/wav")},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Consent description cannot reference public figures, official characters, celebrities, or voice actors"}


def test_voice_sample_upload_creates_local_voice_with_ai_synthesis_label(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app())

    response = client.post(
        "/api/voices",
        data={
            "user_id": "local_user",
            "consent": json.dumps(
                {
                    "authorized": True,
                    "speaker": "self",
                    "description": "my own recorded voice",
                    "display_name": "Local test voice",
                    "ai_synthesis_acknowledged": True,
                }
            ),
        },
        files={"files": ("sample.wav", b"RIFFsample", "audio/wav")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == "local_user"
    assert payload["display_name"] == "Local test voice"
    assert payload["sample_count"] == 1
    assert payload["ai_synthesis_label"] == "AI synthesized voice from locally authorized samples"
    assert "data/voices" in payload["storage_path"].replace("\\", "/")
    assert not Path(payload["storage_path"]).is_absolute()
    assert (tmp_path / payload["storage_path"] / "metadata.json").exists()
