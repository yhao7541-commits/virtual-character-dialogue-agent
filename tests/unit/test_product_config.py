import pytest


def test_product_settings_have_safe_local_defaults(tmp_path) -> None:
    from app.core.config import get_settings

    settings = get_settings(env_path=tmp_path / "missing.env", environ={})

    assert settings.database_url == "sqlite:///data/app.db"
    assert settings.session_ttl_hours == 24 * 30
    assert settings.registration_enabled is True
    assert settings.developer_routes_enabled is True
    assert settings.product_timezone == "Asia/Shanghai"
    assert settings.chat_request_timeout_seconds == 300
    assert settings.support_mode_confidence_threshold == 0.65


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
            "PRODUCT_TIMEZONE": "UTC",
            "CHAT_REQUEST_TIMEOUT_SECONDS": "120",
            "SUPPORT_MODE_CONFIDENCE_THRESHOLD": "0.75",
        }
    )

    assert settings.session_ttl_hours == 48
    assert settings.registration_enabled is False
    assert settings.registration_invite_code == "invite-only"
    assert settings.developer_routes_enabled is False
    assert settings.allow_unsafe_developer_routes is True
    assert settings.product_timezone == "UTC"
    assert settings.chat_request_timeout_seconds == 120
    assert settings.support_mode_confidence_threshold == 0.75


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


@pytest.mark.parametrize("timeout", ["0", "-1", "not-an-int"])
def test_product_settings_reject_invalid_chat_request_timeout(
    tmp_path,
    timeout: str,
) -> None:
    from app.core.config import get_settings

    with pytest.raises(ValueError, match="CHAT_REQUEST_TIMEOUT_SECONDS"):
        get_settings(
            env_path=tmp_path / "missing.env",
            environ={"CHAT_REQUEST_TIMEOUT_SECONDS": timeout},
        )


@pytest.mark.parametrize("threshold", ["-0.1", "1.1", "not-a-float"])
def test_product_settings_reject_invalid_support_mode_confidence_threshold(
    tmp_path,
    threshold: str,
) -> None:
    from app.core.config import get_settings

    with pytest.raises(ValueError, match="SUPPORT_MODE_CONFIDENCE_THRESHOLD"):
        get_settings(
            env_path=tmp_path / "missing.env",
            environ={"SUPPORT_MODE_CONFIDENCE_THRESHOLD": threshold},
        )


def test_validate_settings_rejects_blank_product_timezone() -> None:
    from app.core.config import Settings, validate_settings

    with pytest.raises(ValueError, match="product_timezone"):
        validate_settings(Settings(product_timezone=" "))


def test_validate_settings_rejects_unknown_iana_product_timezone() -> None:
    from app.core.config import Settings, validate_settings

    with pytest.raises(ValueError, match="product_timezone"):
        validate_settings(Settings(product_timezone="Mars/Olympus_Mons"))


def test_composition_root_injects_product_timezone_into_memory_extractor(
    tmp_path,
) -> None:
    from app.core.config import Settings
    from app.db.session import create_session_factory
    from app.main import create_app
    from app.llm.llm_client import BaseLLMClient

    class RecordingLLM(BaseLLMClient):
        def __init__(self) -> None:
            self.messages = None

        def generate(self, messages) -> str:
            self.messages = messages
            return "[]"

    class Orchestrator:
        def __init__(self, llm_client) -> None:
            self.memory_llm_client = llm_client

    llm = RecordingLLM()
    session_factory = create_session_factory(
        f"sqlite:///{(tmp_path / 'composition.db').as_posix()}"
    )
    app = create_app(
        orchestrator=Orchestrator(llm),
        character_manager=object(),
        settings=Settings(product_timezone="UTC"),
        session_factory=session_factory,
    )

    app.state.memory_proposal_extractor.extract("明天聊", "好")

    assert "Product timezone: UTC" in str(llm.messages[0].content)
