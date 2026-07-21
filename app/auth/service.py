from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from pwdlib.exceptions import UnknownHashError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import generate_session_token, hash_session_token
from app.companion.names import normalize_companion_name
from app.core.config import Settings
from app.db.base import utc_now
from app.db.models import AuthSession, User


_REGISTRATION_ERROR = "Registration could not be completed."
_LOGIN_ERROR = "Invalid email or password."
_AUTHENTICATION_REQUIRED = "Authentication required."
_ONBOARDING_ERROR = "Onboarding could not be completed."
_COMPANION_PROFILE_ERROR = "Companion profile could not be updated."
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
        required_invite = self._settings.registration_invite_code
        invite_is_valid = not required_invite or (
            invite_code is not None
            and secrets.compare_digest(
                invite_code.encode("utf-8"),
                required_invite.encode("utf-8"),
            )
        )
        if (
            not adult_confirmed
            or not self._settings.registration_enabled
            or not invite_is_valid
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
        with self._session_factory() as database_session:
            credentials = database_session.execute(
                select(
                    User.id,
                    User.password_hash,
                    User.deleted_at,
                ).where(User.email_normalized == self._normalize_email(email))
            ).one_or_none()

        is_active_user = credentials is not None and credentials.deleted_at is None
        user_id = credentials.id if is_active_user else None
        encoded = (
            credentials.password_hash if is_active_user else _DUMMY_PASSWORD_HASH
        )
        try:
            password_is_valid = verify_password(password, encoded)
        except UnknownHashError:
            raise AuthenticationError(_LOGIN_ERROR) from None
        if user_id is None or not password_is_valid:
            raise AuthenticationError(_LOGIN_ERROR)

        raw_token = generate_session_token()
        now = utc_now()
        try:
            with self._session_factory.begin() as database_session:
                user = database_session.execute(
                    select(User)
                    .where(User.id == user_id)
                    .with_for_update()
                ).scalar_one_or_none()
                if (
                    user is None
                    or user.deleted_at is not None
                    or user.password_hash != encoded
                ):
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
        companion_name: str,
        ai_disclosure_acknowledged: bool = False,
    ) -> User:
        if (
            support_preference not in _SUPPORT_PREFERENCES
            or not ai_disclosure_acknowledged
        ):
            raise AuthError(_ONBOARDING_ERROR)
        try:
            normalized_companion_name = normalize_companion_name(companion_name)
        except (TypeError, ValueError):
            raise AuthError(_ONBOARDING_ERROR) from None

        now = utc_now()
        with self._session_factory.begin() as database_session:
            user = self._active_user(database_session, raw_token, now)
            if user is None:
                raise AuthenticationError(_AUTHENTICATION_REQUIRED)
            user.companion_name = normalized_companion_name
            user.support_preference = support_preference
            user.ai_disclosure_acknowledged_at = now

        return user

    def update_companion_name(
        self,
        raw_token: str,
        companion_name: str,
    ) -> User:
        try:
            normalized_companion_name = normalize_companion_name(companion_name)
        except (TypeError, ValueError):
            raise AuthError(_COMPANION_PROFILE_ERROR) from None

        with self._session_factory.begin() as database_session:
            user = self._active_user(database_session, raw_token, utc_now())
            if user is None:
                raise AuthenticationError(_AUTHENTICATION_REQUIRED)
            user.companion_name = normalized_companion_name

        return user

    def update_support_preference(
        self,
        raw_token: str,
        support_preference: str,
    ) -> User:
        if support_preference not in _SUPPORT_PREFERENCES:
            raise AuthError(_ONBOARDING_ERROR)

        with self._session_factory.begin() as database_session:
            user = self._active_user(database_session, raw_token, utc_now())
            if user is None:
                raise AuthenticationError(_AUTHENTICATION_REQUIRED)
            user.support_preference = support_preference

        return user

    def delete_account(self, raw_token: str, current_password: str) -> None:
        token_hash = hash_session_token(raw_token)
        with self._session_factory() as database_session:
            credentials = database_session.execute(
                select(User.id, User.password_hash)
                .join(AuthSession, AuthSession.user_id == User.id)
                .where(
                    AuthSession.token_hash == token_hash,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > utc_now(),
                    User.deleted_at.is_(None),
                )
            ).one_or_none()

        user_id = credentials.id if credentials is not None else None
        encoded = (
            credentials.password_hash
            if credentials is not None
            else _DUMMY_PASSWORD_HASH
        )
        try:
            password_is_valid = verify_password(current_password, encoded)
        except UnknownHashError:
            raise AccountDeletionError(_ACCOUNT_DELETION_ERROR) from None
        if user_id is None or not current_password or not password_is_valid:
            raise AccountDeletionError(_ACCOUNT_DELETION_ERROR)

        now = utc_now()
        try:
            with self._session_factory.begin() as database_session:
                user = database_session.execute(
                    select(User)
                    .where(User.id == user_id)
                    .with_for_update()
                ).scalar_one_or_none()
                if (
                    user is None
                    or user.deleted_at is not None
                    or user.password_hash != encoded
                ):
                    raise AccountDeletionError(_ACCOUNT_DELETION_ERROR)

                current_session = database_session.execute(
                    select(AuthSession)
                    .where(
                        AuthSession.user_id == user.id,
                        AuthSession.token_hash == token_hash,
                        AuthSession.revoked_at.is_(None),
                        AuthSession.expires_at > now,
                    )
                    .with_for_update()
                ).scalar_one_or_none()
                if current_session is None:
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
