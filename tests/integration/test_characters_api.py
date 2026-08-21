from fastapi.testclient import TestClient

from app.api.schemas import CharacterSummary
from app.core.config import Settings
from app.main import create_app


class FakeCharacterManager:
    def __init__(self) -> None:
        self.profiles = {
            "character_b": {
                "id": "character_b",
                "name": "Beta",
                "profile": "Second profile",
                "personality": "internal personality",
                "speaking_style": "Brief",
                "boundaries": "internal boundaries",
                "rag_filter": {"secret": "hidden"},
            },
            "character_a": {
                "id": "character_a",
                "name": "Alpha",
                "profile": "First profile",
                "personality": "internal personality",
                "speaking_style": "Calm",
                "boundaries": "internal boundaries",
            },
        }

    def list_characters(self) -> list[dict]:
        return [self.profiles["character_a"], self.profiles["character_b"]]

    def get_character(self, character_id: str) -> dict:
        if character_id not in self.profiles:
            raise ValueError(f"Character profile not found: {character_id}")
        return self.profiles[character_id]


def test_list_characters_returns_public_summaries_from_app_state_manager() -> None:
    app = create_app(character_manager=FakeCharacterManager())
    client = TestClient(app)

    response = client.get("/api/characters")

    assert response.status_code == 200
    payload = response.json()
    assert payload == [
        {
            "id": "character_a",
            "name": "Alpha",
            "profile": "First profile",
            "speaking_style": "Calm",
        },
        {
            "id": "character_b",
            "name": "Beta",
            "profile": "Second profile",
            "speaking_style": "Brief",
        },
    ]
    assert [CharacterSummary.model_validate(item).id for item in payload] == [
        "character_a",
        "character_b",
    ]


def test_get_character_returns_one_public_summary() -> None:
    app = create_app(character_manager=FakeCharacterManager())
    client = TestClient(app)

    response = client.get("/api/characters/character_b")

    assert response.status_code == 200
    assert response.json() == {
        "id": "character_b",
        "name": "Beta",
        "profile": "Second profile",
        "speaking_style": "Brief",
    }


def test_get_character_reports_missing_profile_as_404() -> None:
    app = create_app(character_manager=FakeCharacterManager())
    client = TestClient(app)

    response = client.get("/api/characters/missing_character")

    assert response.status_code == 404
    assert response.json() == {"detail": "Character profile not found: missing_character"}


def test_default_app_lists_real_character_profiles() -> None:
    client = TestClient(create_app(settings=Settings(single_character_id="")))

    response = client.get("/api/characters")

    assert response.status_code == 200
    character_ids = [item["id"] for item in response.json()]
    assert character_ids == sorted(character_ids)
    assert "character_001" in character_ids
    assert "genshin_furina" in character_ids
