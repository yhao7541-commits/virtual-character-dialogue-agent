import json
from pathlib import Path

import pytest

from app.characters.character_manager import CharacterManager


def test_get_character_loads_existing_profile(tmp_path) -> None:
    write_profile(tmp_path, valid_profile("character_alpha", name="Alpha"))
    manager = CharacterManager(tmp_path)

    profile = manager.get_character("character_alpha")

    assert profile["id"] == "character_alpha"
    assert profile["name"] == "Alpha"


def test_get_character_reports_missing_profile_id(tmp_path) -> None:
    manager = CharacterManager(tmp_path)

    with pytest.raises(ValueError, match="missing_character"):
        manager.get_character("missing_character")


def test_get_character_rejects_file_id_mismatch(tmp_path) -> None:
    write_profile(tmp_path, {**valid_profile("inside_id"), "id": "inside_id"}, filename="outer_id")
    manager = CharacterManager(tmp_path)

    with pytest.raises(ValueError, match="outer_id"):
        manager.get_character("outer_id")


def test_list_characters_returns_valid_profiles_sorted_by_id(tmp_path) -> None:
    write_profile(tmp_path, valid_profile("character_c", name="C"))
    write_profile(tmp_path, valid_profile("character_a", name="A"))
    write_profile(tmp_path, valid_profile("character_b", name="B"))
    manager = CharacterManager(tmp_path)

    profiles = manager.list_characters()

    assert [profile["id"] for profile in profiles] == [
        "character_a",
        "character_b",
        "character_c",
    ]


def test_validate_profile_reports_missing_and_blank_required_fields() -> None:
    profile = valid_profile("character_blank")
    profile.pop("personality")
    profile["speaking_style"] = " "

    with pytest.raises(ValueError) as exc_info:
        CharacterManager.validate_profile(profile)

    message = str(exc_info.value)

    assert "personality" in message
    assert "speaking_style" in message


def test_validate_profile_rejects_high_risk_material_fields() -> None:
    profile = valid_profile("character_risky")
    profile["voice"] = {"voice_actor_name": "someone"}

    with pytest.raises(ValueError, match="voice_actor_name"):
        CharacterManager.validate_profile(profile)


def test_default_character_manager_lists_existing_profiles() -> None:
    manager = CharacterManager()

    profile_ids = [profile["id"] for profile in manager.list_characters()]

    assert profile_ids == sorted(profile_ids)
    assert "character_001" in profile_ids
    assert "genshin_furina" in profile_ids


def test_single_character_manager_only_exposes_allowed_profile(tmp_path) -> None:
    write_profile(tmp_path, valid_profile("character_alpha", name="Alpha"))
    write_profile(tmp_path, valid_profile("character_beta", name="Beta"))
    manager = CharacterManager(tmp_path, allowed_character_id="character_alpha")

    assert [profile["id"] for profile in manager.list_characters()] == [
        "character_alpha"
    ]
    assert manager.get_character("character_alpha")["name"] == "Alpha"
    with pytest.raises(ValueError, match="character_beta"):
        manager.get_character("character_beta")
    with pytest.raises(PermissionError, match="disabled"):
        manager.create_character_for_user("user_1", valid_profile("custom_beta"))


def write_profile(profile_dir: Path, profile: dict, *, filename: str | None = None) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    path = profile_dir / f"{filename or profile['id']}.json"
    path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")


def valid_profile(profile_id: str, *, name: str = "Test Character") -> dict:
    return {
        "id": profile_id,
        "name": name,
        "profile": "用于测试的本地学习角色。",
        "personality": "冷静、可靠。",
        "speaking_style": "简洁，清楚。",
        "boundaries": "不得声称自己是真人。不得声称自己代表官方。不得提供危险建议。",
    }
