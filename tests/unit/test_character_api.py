from app.api.characters import _to_summary


def test_character_summary_includes_welcome_description() -> None:
    summary = _to_summary(
        {
            "id": "character_alpha",
            "name": "Alpha",
            "profile": "用于提示词的角色设定。",
            "personality": "冷静可靠。",
            "speaking_style": "简洁清晰。",
            "welcome_description": "Alpha 会用冷静直接的方式陪你梳理问题。",
            "boundaries": "不得声称自己是真人。",
        }
    )

    assert summary["welcome_description"] == "Alpha 会用冷静直接的方式陪你梳理问题。"
