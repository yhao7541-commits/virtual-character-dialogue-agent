import json
from pathlib import Path
from typing import Any


PROFILE_DIR = Path("app/characters/profiles")
EXPECTED_PROFILE_IDS = {
    "character_001",
    "genshin_furina",
    "genshin_navia",
    "genshin_raiden",
    "genshin_kazuha",
}
REQUIRED_STRING_FIELDS = {
    "id",
    "name",
    "profile",
    "welcome_description",
    "personality",
    "speaking_style",
    "boundaries",
}
HIGH_RISK_FIELDS = {
    "official_character_name",
    "official_voice",
    "official_artwork",
    "official_lines",
    "voice_actor",
    "voice_actor_name",
    "voice_actor_timbre",
    "seiyuu",
    "source_ip",
    "ip_owner",
}
HIGH_RISK_CONTENT_TERMS = {
    "官方语音",
    "官方音频",
    "官方立绘",
    "官方台词",
    "声优音色",
    "声优本人",
    "明星声音",
}


def test_character_profile_files_exist_and_use_expected_ids() -> None:
    profiles = load_profiles()
    profile_ids = {profile["id"] for profile in profiles}

    assert EXPECTED_PROFILE_IDS <= profile_ids
    for profile in profiles:
        assert (PROFILE_DIR / f"{profile['id']}.json").exists()


def test_character_profiles_contain_required_non_empty_fields() -> None:
    profiles = load_profiles()

    for profile in profiles:
        assert REQUIRED_STRING_FIELDS <= set(profile)
        for field_name in REQUIRED_STRING_FIELDS:
            assert isinstance(profile[field_name], str)
            assert profile[field_name].strip()


def test_character_profiles_use_unique_welcome_descriptions() -> None:
    profiles = load_profiles()
    descriptions = [profile["welcome_description"] for profile in profiles]

    assert len(descriptions) == len(set(descriptions))


def test_character_profiles_do_not_embed_official_source_material() -> None:
    profiles = load_profiles()

    for profile in profiles:
        normalized_keys = {key.lower() for key in flatten_keys(profile)}

        assert normalized_keys.isdisjoint(HIGH_RISK_FIELDS)
        assert not risky_terms_in_profile_body(profile)


def test_character_profiles_include_safety_boundaries() -> None:
    profiles = load_profiles()

    for profile in profiles:
        boundaries = profile["boundaries"]

        assert "真人" in boundaries
        assert "官方" in boundaries
        assert "危险建议" in boundaries


def test_production_companion_profile_is_generic_and_non_personal() -> None:
    profile = json.loads(
        (PROFILE_DIR / "character_001.json").read_text(encoding="utf-8")
    )
    body = "\n".join(str(value) for value in profile.values())

    assert profile["id"] == "character_001"
    assert profile["name"] == "AI陪伴者"
    assert all(
        term not in body
        for term in {"云翎", "北境边城", "原创旅者", "地方传闻", "旧地图"}
    )
    assert "心理医生" in profile["boundaries"]
    assert "紧急服务" in profile["boundaries"]
    assert "情感依赖" in profile["boundaries"]
    assert "排他" in profile["boundaries"]


def load_profiles() -> list[dict[str, Any]]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(PROFILE_DIR.glob("*.json"))
    ]


def flatten_keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        keys = list(value.keys())
        for child in value.values():
            keys.extend(flatten_keys(child))
        return keys
    if isinstance(value, list):
        keys: list[str] = []
        for child in value:
            keys.extend(flatten_keys(child))
        return keys
    return []


def risky_terms_in_profile_body(profile: dict[str, Any]) -> bool:
    body_fields = ["name", "profile", "welcome_description", "personality", "speaking_style"]
    body_text = "\n".join(str(profile.get(field_name, "")) for field_name in body_fields)
    return any(term in body_text for term in HIGH_RISK_CONTENT_TERMS)
