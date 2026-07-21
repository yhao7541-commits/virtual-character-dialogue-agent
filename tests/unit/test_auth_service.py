from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.passwords import verify_password
from app.auth.service import (
    AccountDeletionError,
    AuthError,
    AuthenticationError,
    AuthService,
    RegistrationError,
)
from app.auth.tokens import hash_session_token
from app.core.config import Settings
from app.db.base import Base, utc_now
from app.db.models import AuthSession, Conversation, Message, User
from app.db.session import create_session_factory


PASSWORD = "correct horse battery staple"
REGISTRATION_ERROR = "Registration could not be completed."
LOGIN_ERROR = "Invalid email or password."
ACCOUNT_DELETION_ERROR = "Account deletion could not be completed."


def sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture
def session_factory(tmp_path: Path):
    factory = create_session_factory(sqlite_url(tmp_path / "auth.db"))
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)
    yield factory
    engine.dispose()


@pytest.fixture
def service(session_factory: sessionmaker[Session]) -> AuthService:
    return AuthService(session_factory, Settings(session_ttl_hours=48))


def register(
    service: AuthService,
    email: str = "user@example.com",
) -> tuple[User, str]:
    return service.register(
        email=email,
        password=PASSWORD,
        adult_confirmed=True,
        terms_version="terms-v1",
        privacy_version="privacy-v1",
    )


def after_next_session_transaction(action) -> None:
    def run_action(_session: Session, transaction) -> None:
        if transaction.parent is None:
            action()

    event.listen(Session, "after_transaction_end", run_action, once=True)


def test_registration_enforces_adult_enabled_and_invite_gates(
    session_factory: sessionmaker[Session],
) -> None:
    default_service = AuthService(session_factory, Settings())
    with pytest.raises(RegistrationError, match=f"^{REGISTRATION_ERROR}$"):
        default_service.register(
            email="minor@example.com",
            password=PASSWORD,
            adult_confirmed=False,
            terms_version="terms-v1",
            privacy_version="privacy-v1",
        )

    disabled_service = AuthService(
        session_factory,
        Settings(registration_enabled=False),
    )
    with pytest.raises(RegistrationError, match=f"^{REGISTRATION_ERROR}$"):
        register(disabled_service, "disabled@example.com")

    invite_service = AuthService(
        session_factory,
        Settings(registration_invite_code="pilot-only"),
    )
    for invite_code in (None, "wrong"):
        with pytest.raises(RegistrationError, match=f"^{REGISTRATION_ERROR}$"):
            invite_service.register(
                email=f"invite-{invite_code}@example.com",
                password=PASSWORD,
                adult_confirmed=True,
                terms_version="terms-v1",
                privacy_version="privacy-v1",
                invite_code=invite_code,
            )

    invited_user, _ = invite_service.register(
        email="invited@example.com",
        password=PASSWORD,
        adult_confirmed=True,
        terms_version="terms-v1",
        privacy_version="privacy-v1",
        invite_code="pilot-only",
    )

    assert invited_user.email_normalized == "invited@example.com"


def test_registration_uses_constant_time_invite_comparison(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    comparisons: list[tuple[bytes, bytes]] = []

    def compare_invite(candidate: bytes, expected: bytes) -> bool:
        comparisons.append((candidate, expected))
        return candidate == expected

    monkeypatch.setattr("app.auth.service.secrets.compare_digest", compare_invite)
    invite_service = AuthService(
        session_factory,
        Settings(registration_invite_code="pilot-only"),
    )

    invite_service.register(
        email="invited@example.com",
        password=PASSWORD,
        adult_confirmed=True,
        terms_version="terms-v1",
        privacy_version="privacy-v1",
        invite_code="pilot-only",
    )

    assert comparisons == [(b"pilot-only", b"pilot-only")]


def test_registration_handles_non_ascii_invite_codes_with_public_errors(
    session_factory: sessionmaker[Session],
) -> None:
    invite_service = AuthService(
        session_factory,
        Settings(registration_invite_code="试点邀请码"),
    )

    invited_user, _ = invite_service.register(
        email="invited@example.com",
        password=PASSWORD,
        adult_confirmed=True,
        terms_version="terms-v1",
        privacy_version="privacy-v1",
        invite_code="试点邀请码",
    )

    assert invited_user.email_normalized == "invited@example.com"
    with pytest.raises(RegistrationError, match=f"^{REGISTRATION_ERROR}$"):
        invite_service.register(
            email="rejected@example.com",
            password=PASSWORD,
            adult_confirmed=True,
            terms_version="terms-v1",
            privacy_version="privacy-v1",
            invite_code="错误邀请码",
        )


def test_registration_normalizes_email_and_hides_duplicate_database_error(
    service: AuthService,
) -> None:
    user, _ = register(service, "  User@Example.COM ")

    assert user.email_normalized == "user@example.com"
    with pytest.raises(RegistrationError, match=f"^{REGISTRATION_ERROR}$"):
        register(service, " USER@example.com  ")


def test_registration_persists_only_password_and_token_hashes_with_consent(
    session_factory: sessionmaker[Session],
) -> None:
    settings = Settings(session_ttl_hours=6)
    service = AuthService(session_factory, settings)
    before = utc_now()

    returned_user, raw_token = register(service)

    after = utc_now()
    assert returned_user.email_normalized == "user@example.com"
    with session_factory() as database_session:
        stored_user = database_session.get(User, returned_user.id)
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
        assert stored_user is not None
        assert stored_user.password_hash != PASSWORD
        assert PASSWORD not in stored_user.password_hash
        assert stored_user.password_hash.startswith("$argon2")
        assert verify_password(PASSWORD, stored_user.password_hash) is True
        assert stored_user.adult_confirmed_at is not None
        assert stored_user.companion_name is None
        assert stored_user.terms_version == "terms-v1"
        assert stored_user.privacy_version == "privacy-v1"
        assert stored_session.user_id == stored_user.id
        assert stored_session.token_hash == hash_session_token(raw_token)
        assert stored_session.token_hash != raw_token
        assert before + timedelta(hours=6) <= stored_session.expires_at
        assert stored_session.expires_at <= after + timedelta(hours=6)
        assert database_session.scalar(select(func.count()).select_from(Conversation)) == 0
        assert database_session.scalar(select(func.count()).select_from(Message)) == 0


def test_login_creates_new_session_and_does_not_reveal_account_existence(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, registration_token = register(service)

    logged_in_user, login_token = service.login(" USER@EXAMPLE.COM ", PASSWORD)

    assert logged_in_user.id == user.id
    assert login_token != registration_token
    with session_factory() as database_session:
        session_count = database_session.scalar(
            select(func.count()).select_from(AuthSession)
        )
    assert session_count == 2

    login_errors = []
    for email, password in (
        ("user@example.com", "wrong"),
        ("missing@example.com", "wrong"),
    ):
        with pytest.raises(AuthenticationError) as error:
            service.login(email, password)
        login_errors.append(str(error.value))

    assert login_errors == [LOGIN_ERROR, LOGIN_ERROR]

    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        stored_user.deleted_at = utc_now()

    with pytest.raises(AuthenticationError, match=f"^{LOGIN_ERROR}$"):
        service.login("user@example.com", PASSWORD)


def test_login_failure_paths_all_perform_password_verification(
    service: AuthService,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    register(service, "active@example.com")
    deleted_user, _ = register(service, "deleted@example.com")
    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, deleted_user.id)
        assert stored_user is not None
        stored_user.deleted_at = utc_now()

    verified_hashes: list[str] = []

    def reject_password(_password: str, encoded: str) -> bool:
        verified_hashes.append(encoded)
        return False

    monkeypatch.setattr("app.auth.service.verify_password", reject_password)

    for email in ("active@example.com", "missing@example.com", "deleted@example.com"):
        with pytest.raises(AuthenticationError, match=f"^{LOGIN_ERROR}$"):
            service.login(email, "wrong")

    assert len(verified_hashes) == 3
    assert all(encoded.startswith("$argon2") for encoded in verified_hashes)


def test_login_converts_unknown_password_hash_to_public_error(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, _ = register(service)
    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        stored_user.password_hash = "not-a-hash"

    with pytest.raises(AuthenticationError, match=f"^{LOGIN_ERROR}$"):
        service.login("user@example.com", PASSWORD)

    with session_factory() as database_session:
        session_count = database_session.scalar(
            select(func.count()).select_from(AuthSession)
        )
    assert session_count == 1


def test_login_verifies_password_without_holding_database_connection(
    service: AuthService,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    register(service)
    engine = session_factory.kw["bind"]

    def verify_without_connection(password: str, encoded: str) -> bool:
        assert engine.pool.checkedout() == 0
        return verify_password(password, encoded)

    monkeypatch.setattr("app.auth.service.verify_password", verify_without_connection)

    logged_in_user, _ = service.login("user@example.com", PASSWORD)

    assert logged_in_user.email_normalized == "user@example.com"


def test_login_rechecks_user_after_password_verification(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, _ = register(service)

    def delete_user() -> None:
        with session_factory.begin() as database_session:
            stored_user = database_session.get(User, user.id)
            assert stored_user is not None
            stored_user.deleted_at = utc_now()

    after_next_session_transaction(delete_user)

    with pytest.raises(AuthenticationError, match=f"^{LOGIN_ERROR}$"):
        service.login("user@example.com", PASSWORD)

    with session_factory() as database_session:
        session_count = database_session.scalar(
            select(func.count()).select_from(AuthSession)
        )
    assert session_count == 1


def test_authenticate_rejects_unknown_revoked_expired_and_deleted_sessions(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, valid_token = register(service, "valid@example.com")
    assert service.authenticate(valid_token).id == user.id
    assert service.authenticate("unknown-token") is None

    revoked_user, revoked_token = register(service, "revoked@example.com")
    with session_factory.begin() as database_session:
        stored_session = database_session.execute(
            select(AuthSession).where(AuthSession.user_id == revoked_user.id)
        ).scalar_one()
        stored_session.revoked_at = utc_now()
    assert service.authenticate(revoked_token) is None

    expired_user, expired_token = register(service, "expired@example.com")
    with session_factory.begin() as database_session:
        stored_session = database_session.execute(
            select(AuthSession).where(AuthSession.user_id == expired_user.id)
        ).scalar_one()
        stored_session.expires_at = utc_now() - timedelta(seconds=1)
    assert service.authenticate(expired_token) is None

    deleted_user, deleted_token = register(service, "deleted@example.com")
    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, deleted_user.id)
        assert stored_user is not None
        stored_user.deleted_at = utc_now()
    assert service.authenticate(deleted_token) is None


def test_logout_is_idempotent_and_revokes_current_session(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    _, raw_token = register(service)

    service.logout(raw_token)
    service.logout(raw_token)
    service.logout("unknown-token")

    assert service.authenticate(raw_token) is None
    with session_factory() as database_session:
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
        assert stored_session.revoked_at is not None


@pytest.mark.parametrize("support_preference", ["listen", "comfort", "problem_solve"])
def test_complete_onboarding_accepts_supported_preferences(
    service: AuthService,
    session_factory: sessionmaker[Session],
    support_preference: str,
) -> None:
    user, raw_token = register(service, f"{support_preference}@example.com")

    updated_user = service.complete_onboarding(
        raw_token,
        support_preference,
        "  晚星  ",
        ai_disclosure_acknowledged=True,
    )

    assert updated_user.id == user.id
    assert updated_user.companion_name == "晚星"
    assert updated_user.support_preference == support_preference
    assert updated_user.ai_disclosure_acknowledged_at is not None
    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.companion_name == "晚星"
        assert stored_user.support_preference == support_preference
        assert stored_user.ai_disclosure_acknowledged_at is not None


def test_complete_onboarding_rejects_invalid_or_unauthenticated_requests(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    with pytest.raises(AuthError, match="Onboarding could not be completed"):
        service.complete_onboarding(raw_token, "give_advice", "晚星")
    with pytest.raises(AuthError, match="Onboarding could not be completed"):
        service.complete_onboarding(
            raw_token,
            "listen",
            "晚星",
            ai_disclosure_acknowledged=False,
        )
    with pytest.raises(AuthError, match="Onboarding could not be completed"):
        service.complete_onboarding(
            raw_token,
            "listen",
            "   ",
            ai_disclosure_acknowledged=True,
        )
    with pytest.raises(AuthenticationError, match="Authentication required"):
        service.complete_onboarding(
            "unknown-token",
            "listen",
            "晚星",
            ai_disclosure_acknowledged=True,
        )

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.companion_name is None
        assert stored_user.support_preference is None
        assert stored_user.ai_disclosure_acknowledged_at is None


def test_complete_onboarding_requires_explicit_ai_disclosure_acknowledgement(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    with pytest.raises(AuthError, match="Onboarding could not be completed"):
        service.complete_onboarding(raw_token, "listen", "晚星")

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.companion_name is None
        assert stored_user.support_preference is None
        assert stored_user.ai_disclosure_acknowledged_at is None


def test_update_support_preference_does_not_acknowledge_ai_disclosure(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    updated_user = service.update_support_preference(raw_token, "comfort")

    assert updated_user.support_preference == "comfort"
    assert updated_user.ai_disclosure_acknowledged_at is None
    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.support_preference == "comfort"
        assert stored_user.ai_disclosure_acknowledged_at is None


def test_update_support_preference_rejects_invalid_or_unauthenticated_requests(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    with pytest.raises(AuthError, match="Onboarding could not be completed"):
        service.update_support_preference(raw_token, "give_advice")
    with pytest.raises(AuthenticationError, match="Authentication required"):
        service.update_support_preference("unknown-token", "listen")

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.support_preference is None
        assert stored_user.ai_disclosure_acknowledged_at is None


def test_update_companion_name_normalizes_and_updates_only_current_user(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    first_user, first_token = register(service, "first@example.com")
    second_user, second_token = register(service, "second@example.com")
    service.complete_onboarding(
        first_token,
        "comfort",
        "晚星",
        ai_disclosure_acknowledged=True,
    )
    service.complete_onboarding(
        second_token,
        "listen",
        "月见",
        ai_disclosure_acknowledged=True,
    )

    updated_user = service.update_companion_name(first_token, "  Ｌｕｎａ１２  ")

    assert updated_user.id == first_user.id
    assert updated_user.companion_name == "Luna12"
    with session_factory() as database_session:
        stored_first = database_session.get(User, first_user.id)
        stored_second = database_session.get(User, second_user.id)
        assert stored_first is not None
        assert stored_second is not None
        assert stored_first.companion_name == "Luna12"
        assert stored_first.support_preference == "comfort"
        assert stored_first.ai_disclosure_acknowledged_at is not None
        assert stored_second.companion_name == "月见"


def test_update_companion_name_rejects_invalid_or_unauthenticated_requests(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    with pytest.raises(AuthError, match="Companion profile could not be updated"):
        service.update_companion_name(raw_token, "   ")
    with pytest.raises(AuthenticationError, match="Authentication required"):
        service.update_companion_name("unknown-token", "晚星")

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.companion_name is None


def test_delete_account_requires_current_password_and_revokes_all_sessions(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, first_token = register(service)
    _, second_token = service.login("user@example.com", PASSWORD)

    for current_password in ("", "wrong"):
        with pytest.raises(
            AccountDeletionError,
            match=f"^{ACCOUNT_DELETION_ERROR}$",
        ):
            service.delete_account(first_token, current_password)
        assert service.authenticate(first_token) is not None
        assert service.authenticate(second_token) is not None

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.deleted_at is None
        sessions = database_session.scalars(select(AuthSession)).all()
        assert all(stored_session.revoked_at is None for stored_session in sessions)

    service.delete_account(first_token, PASSWORD)

    assert service.authenticate(first_token) is None
    assert service.authenticate(second_token) is None
    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.deleted_at is not None
        sessions = database_session.scalars(select(AuthSession)).all()
        assert all(stored_session.revoked_at is not None for stored_session in sessions)


def test_delete_account_converts_unknown_password_hash_to_public_error(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)
    with session_factory.begin() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        stored_user.password_hash = "not-a-hash"

    with pytest.raises(
        AccountDeletionError,
        match=f"^{ACCOUNT_DELETION_ERROR}$",
    ):
        service.delete_account(raw_token, PASSWORD)

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        stored_session = database_session.execute(select(AuthSession)).scalar_one()
        assert stored_user is not None
        assert stored_user.deleted_at is None
        assert stored_session.revoked_at is None


def test_delete_account_verifies_password_without_holding_database_connection(
    service: AuthService,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, raw_token = register(service)
    engine = session_factory.kw["bind"]

    def verify_without_connection(password: str, encoded: str) -> bool:
        assert engine.pool.checkedout() == 0
        return verify_password(password, encoded)

    monkeypatch.setattr("app.auth.service.verify_password", verify_without_connection)

    service.delete_account(raw_token, PASSWORD)

    assert service.authenticate(raw_token) is None


def test_delete_account_rechecks_current_session_after_password_verification(
    service: AuthService,
    session_factory: sessionmaker[Session],
) -> None:
    user, raw_token = register(service)

    def revoke_current_session() -> None:
        with session_factory.begin() as database_session:
            stored_session = database_session.execute(select(AuthSession)).scalar_one()
            stored_session.revoked_at = utc_now()

    after_next_session_transaction(revoke_current_session)

    with pytest.raises(
        AccountDeletionError,
        match=f"^{ACCOUNT_DELETION_ERROR}$",
    ):
        service.delete_account(raw_token, PASSWORD)

    with session_factory() as database_session:
        stored_user = database_session.get(User, user.id)
        assert stored_user is not None
        assert stored_user.deleted_at is None
