from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import generate_session_token, hash_session_token
from app.core.config import Settings
from app.db.base import utc_now
from app.db.models import AuthSession, User


_REGISTRATION_ERROR = "Registration could not be completed."
_LOGIN_ERROR = "Invalid email or password."
_AUTHENTICATION_REQUIRED = "Authentication required."
_ONBOARDING_ERROR = "Onboarding could not be completed."
_ACCOUNT_DELETION_ERROR = "Account deletion could not be completed."
_SUPPORT_PREFERENCES = frozenset({"listen", "comfort", "problem_solve"})
_DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-login-verification")


class AuthError(Exception):
    """Public authentication-service error."""


class RegistrationError(AuthError):
    """Public registration error."""


class AuthenticationError(AuthError):
    """Public credential or session error."""


class AccountDeletionError(AuthError):
    """Public account-deletion error."""


class AuthService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings

    def register(
        self,
        email: str,
        password: str,
        adult_confirmed: bool,
        terms_version: str,
        privacy_version: str,
        invite_code: str | None = None,
    ) -> tuple[User, str]:
        if (
            not adult_confirmed
            or not self._settings.registration_enabled
            or (
                self._settings.registration_invite_code
                and invite_code != self._settings.registration_invite_code
            )
        ):
            raise RegistrationError(_REGISTRATION_ERROR)

        now = utc_now()
        raw_token = generate_session_token()
        user = User(
            email_normalized=self._normalize_email(email),
            password_hash=hash_password(password),
            adult_confirmed_at=now,
            terms_version=terms_version,
            privacy_version=privacy_version,
        )

        try:
            with self._session_factory.begin() as database_session:
                database_session.add(user)
                database_session.flush()
                database_session.add(
                    self._new_session(
                        user_id=user.id,
                        raw_token=raw_token,
                        now=now,
                    )
                )
        except IntegrityError:
            raise RegistrationError(_REGISTRATION_ERROR) from None

        return user, raw_token

    def login(self, email: str, password: str) -> tuple[User, str]:
        raw_token = generate_session_token()
        now = utc_now()

        try:
            with self._session_factory.begin() as database_session:
                user = database_session.execute(
                    select(User).where(
                        User.email_normalized == self._normalize_email(email)
                    )
                ).scalar_one_or_none()
                is_active_user = user is not None and user.deleted_at is None
                encoded = (
                    user.password_hash if is_active_user else _DUMMY_PASSWORD_HASH
                )
                password_is_valid = verify_password(password, encoded)
                if not is_active_user or not password_is_valid:
                    raise AuthenticationError(_LOGIN_ERROR)

                database_session.add(
                    self._new_session(
                        user_id=user.id,
                        raw_token=raw_token,
                        now=now,
                    )
                )
        except IntegrityError:
            raise AuthenticationError(_LOGIN_ERROR) from None

        return user, raw_token

    def logout(self, raw_token: str) -> None:
        now = utc_now()
        with self._session_factory.begin() as database_session:
            auth_session = database_session.execute(
                select(AuthSession).where(
                    AuthSession.token_hash == hash_session_token(raw_token)
                )
            ).scalar_one_or_none()
            if auth_session is not None and auth_session.revoked_at is None:
                auth_session.revoked_at = now

    def authenticate(self, raw_token: str) -> User | None:
        with self._session_factory() as database_session:
            return self._active_user(database_session, raw_token, utc_now())

    def complete_onboarding(
        self,
        raw_token: str,
        support_preference: str,
        ai_disclosure_acknowledged: bool = True,
    ) -> User:
        if (
            support_preference not in _SUPPORT_PREFERENCES
            or not ai_disclosure_acknowledged
        ):
            raise AuthError(_ONBOARDING_ERROR)

        now = utc_now()
        with self._session_factory.begin() as database_session:
            user = self._active_user(database_session, raw_token, now)
            if user is None:
                raise AuthenticationError(_AUTHENTICATION_REQUIRED)
            user.support_preference = support_preference
            user.ai_disclosure_acknowledged_at = now

        return user

    def delete_account(self, raw_token: str, current_password: str) -> None:
        now = utc_now()
        try:
            with self._session_factory.begin() as database_session:
                user = self._active_user(database_session, raw_token, now)
                if (
                    user is None
                    or not current_password
                    or not verify_password(current_password, user.password_hash)
                ):
                    raise AccountDeletionError(_ACCOUNT_DELETION_ERROR)

                user.deleted_at = now
                database_session.execute(
                    update(AuthSession)
                    .where(
                        AuthSession.user_id == user.id,
                        AuthSession.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
        except IntegrityError:
            raise AccountDeletionError(_ACCOUNT_DELETION_ERROR) from None

    def _active_user(
        self,
        database_session: Session,
        raw_token: str,
        now: datetime,
    ) -> User | None:
        return database_session.execute(
            select(User)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.token_hash == hash_session_token(raw_token),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                User.deleted_at.is_(None),
            )
        ).scalar_one_or_none()

    def _new_session(
        self,
        user_id: str,
        raw_token: str,
        now: datetime,
    ) -> AuthSession:
        return AuthSession(
            user_id=user_id,
            token_hash=hash_session_token(raw_token),
            expires_at=now + timedelta(hours=self._settings.session_ttl_hours),
        )

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()
