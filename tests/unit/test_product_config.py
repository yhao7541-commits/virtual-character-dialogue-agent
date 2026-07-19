import pytest


def test_product_settings_have_safe_local_defaults(tmp_path) -> None:
    from app.core.config import get_settings

    settings = get_settings(env_path=tmp_path / "missing.env", environ={})

    assert settings.database_url == "sqlite:///data/app.db"
    assert settings.session_ttl_hours == 24 * 30
    assert settings.registration_enabled is True
    assert settings.developer_routes_enabled is True


def test_production_rejects_developer_routes_without_override() -> None:
    from app.core.config import Settings, validate_settings

    settings = Settings(
        app_env="production",
        developer_routes_enabled=True,
        allow_unsafe_developer_routes=False,
    )

    with pytest.raises(ValueError, match="developer routes"):
        validate_settings(settings)


def test_product_settings_parse_environment_values(tmp_path) -> None:
    from app.core.config import get_settings

    settings = get_settings(
        env_path=tmp_path / "missing.env",
        environ={
            "SESSION_TTL_HOURS": "48",
            "REGISTRATION_ENABLED": "false",
            "REGISTRATION_INVITE_CODE": "invite-only",
            "DEVELOPER_ROUTES_ENABLED": "false",
            "ALLOW_UNSAFE_DEVELOPER_ROUTES": "true",
        }
    )

    assert settings.session_ttl_hours == 48
    assert settings.registration_enabled is False
    assert settings.registration_invite_code == "invite-only"
    assert settings.developer_routes_enabled is False
    assert settings.allow_unsafe_developer_routes is True


def test_product_settings_reject_non_positive_session_ttl(tmp_path) -> None:
    from app.core.config import get_settings

    with pytest.raises(ValueError, match="SESSION_TTL_HOURS"):
        get_settings(
            env_path=tmp_path / "missing.env",
            environ={"SESSION_TTL_HOURS": "0"},
        )


@pytest.mark.parametrize("session_ttl_hours", [0, -1])
def test_validate_settings_rejects_non_positive_session_ttl(
    session_ttl_hours: int,
) -> None:
    from app.core.config import Settings, validate_settings

    settings = Settings(session_ttl_hours=session_ttl_hours)

    with pytest.raises(ValueError, match="session_ttl_hours"):
        validate_settings(settings)
