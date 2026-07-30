"""SQLite persistence for users, sessions, and private characters."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PASSWORD_MIN_LENGTH = 8
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1


class ProductStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    @classmethod
    def from_database_url(cls, database_url: str) -> "ProductStore":
        prefix = "sqlite:///"
        if not isinstance(database_url, str) or not database_url.startswith(prefix):
            raise ValueError("Only sqlite:/// database URLs are supported in this release")
        raw_path = database_url[len(prefix) :]
        if not raw_path:
            raise ValueError("SQLite database URL requires a file path")
        return cls(Path(raw_path))

    def create_user(self, email: str, password: str) -> dict[str, Any]:
        normalized_email = normalize_email(email)
        password_hash = hash_password(password)
        user = {
            "id": f"user_{uuid4().hex}",
            "email": normalized_email,
            "created_at": _now_iso(),
        }
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO users (id, email, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user["id"], user["email"], password_hash, user["created_at"]),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Email is already registered") from exc
        return user

    def authenticate_user(self, email: str, password: str) -> dict[str, Any] | None:
        normalized_email = normalize_email(email)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, email, password_hash, created_at
                FROM users
                WHERE email = ?
                """,
                (normalized_email,),
            ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return None
        return _public_user(row)

    def create_session(self, user_id: str, *, ttl_hours: int) -> str:
        if ttl_hours <= 0:
            raise ValueError("Session TTL must be positive")
        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE expires_at <= ?",
                (now.isoformat(),),
            )
            connection.execute(
                """
                INSERT INTO sessions (token_hash, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    _token_hash(token),
                    user_id,
                    now.isoformat(),
                    (now + timedelta(hours=ttl_hours)).isoformat(),
                ),
            )
        return token

    def delete_expired_sessions(self, *, now: datetime | None = None) -> int:
        cutoff = now or datetime.now(UTC)
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE expires_at <= ?",
                (cutoff.astimezone(UTC).isoformat(),),
            )
        return cursor.rowcount

    def ping(self) -> bool:
        try:
            with self._connect() as connection:
                row = connection.execute("SELECT 1 AS ok").fetchone()
        except sqlite3.Error:
            return False
        return row is not None and row["ok"] == 1

    def get_user_by_session(self, token: str) -> dict[str, Any] | None:
        if not isinstance(token, str) or not token:
            return None
        now = _now_iso()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT users.id, users.email, users.created_at
                FROM sessions
                JOIN users ON users.id = sessions.user_id
                WHERE sessions.token_hash = ? AND sessions.expires_at > ?
                """,
                (_token_hash(token), now),
            ).fetchone()
        return _public_user(row) if row is not None else None

    def revoke_session(self, token: str) -> None:
        if not isinstance(token, str) or not token:
            return
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?",
                (_token_hash(token),),
            )

    def user_exists(self, user_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return row is not None

    def verify_user_password(self, user_id: str, password: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return row is not None and verify_password(password, row["password_hash"])

    def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
    ) -> bool:
        new_password_hash = hash_password(new_password)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if row is None or not verify_password(current_password, row["password_hash"]):
                return False
            connection.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (new_password_hash, user_id),
            )
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return True

    def delete_user(self, user_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return cursor.rowcount > 0

    def list_private_characters(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, owner_id, name, profile, personality, speaking_style,
                       boundaries, welcome_description, created_at, updated_at
                FROM private_characters
                WHERE owner_id = ?
                ORDER BY updated_at DESC, id ASC
                """,
                (owner_id,),
            ).fetchall()
        return [_private_character(row) for row in rows]

    def get_private_character(
        self,
        owner_id: str,
        character_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, owner_id, name, profile, personality, speaking_style,
                       boundaries, welcome_description, created_at, updated_at
                FROM private_characters
                WHERE owner_id = ? AND id = ?
                """,
                (owner_id, character_id),
            ).fetchone()
        return _private_character(row) if row is not None else None

    def create_private_character(
        self,
        owner_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        character_id = f"custom_{uuid4().hex}"
        now = _now_iso()
        payload = _validated_character_fields(fields, partial=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO private_characters (
                    id, owner_id, name, profile, personality, speaking_style,
                    boundaries, welcome_description, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    character_id,
                    owner_id,
                    payload["name"],
                    payload["profile"],
                    payload["personality"],
                    payload["speaking_style"],
                    payload["boundaries"],
                    payload.get("welcome_description"),
                    now,
                    now,
                ),
            )
        result = self.get_private_character(owner_id, character_id)
        if result is None:
            raise RuntimeError("Private character creation failed")
        return result

    def update_private_character(
        self,
        owner_id: str,
        character_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any] | None:
        payload = _validated_character_fields(fields, partial=True)
        if not payload:
            return self.get_private_character(owner_id, character_id)

        assignments = [f"{field_name} = ?" for field_name in payload]
        values = list(payload.values())
        assignments.append("updated_at = ?")
        values.append(_now_iso())
        values.extend((owner_id, character_id))
        with self._connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE private_characters
                SET {", ".join(assignments)}
                WHERE owner_id = ? AND id = ?
                """,
                values,
            )
        if cursor.rowcount == 0:
            return None
        return self.get_private_character(owner_id, character_id)

    def delete_private_character(self, owner_id: str, character_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM private_characters
                WHERE owner_id = ? AND id = ?
                """,
                (owner_id, character_id),
            )
        return cursor.rowcount > 0

    def _connect(self) -> sqlite3.Connection:
        self._ensure_schema()
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.database_path, timeout=10)
            try:
                connection.execute("PRAGMA foreign_keys = ON")
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id TEXT PRIMARY KEY,
                        email TEXT NOT NULL UNIQUE,
                        password_hash TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        created_at TEXT NOT NULL,
                        expires_at TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_sessions_user_id
                    ON sessions(user_id);

                    CREATE TABLE IF NOT EXISTS private_characters (
                        id TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        profile TEXT NOT NULL,
                        personality TEXT NOT NULL,
                        speaking_style TEXT NOT NULL,
                        boundaries TEXT NOT NULL,
                        welcome_description TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_private_characters_owner
                    ON private_characters(owner_id);
                    """
                )
                connection.execute("PRAGMA journal_mode = WAL")
                connection.commit()
            finally:
                connection.close()
            self._schema_ready = True


def normalize_email(email: str) -> str:
    if not isinstance(email, str):
        raise ValueError("Email must be a string")
    normalized = email.strip().casefold()
    if len(normalized) > 254 or not EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Enter a valid email address")
    return normalized


def hash_password(password: str) -> str:
    password_bytes = _password_bytes(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password_bytes,
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
        f"{_b64(salt)}${_b64(digest)}"
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        digest = hashlib.scrypt(
            _password_bytes(password),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
        )
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(digest, _unb64(expected))


def _password_bytes(password: str) -> bytes:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must contain at least {PASSWORD_MIN_LENGTH} characters")
    if len(password) > 256:
        raise ValueError("Password is too long")
    return password.encode("utf-8")


def _validated_character_fields(
    fields: dict[str, Any],
    *,
    partial: bool,
) -> dict[str, Any]:
    allowed = {
        "name",
        "profile",
        "personality",
        "speaking_style",
        "boundaries",
        "welcome_description",
    }
    required = allowed - {"welcome_description"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unsupported character fields: {', '.join(sorted(unknown))}")
    if not partial:
        missing = required - set(fields)
        if missing:
            raise ValueError(f"Missing character fields: {', '.join(sorted(missing))}")

    payload: dict[str, Any] = {}
    for field_name, value in fields.items():
        if field_name == "welcome_description" and value is None:
            payload[field_name] = None
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must be a non-empty string")
        cleaned = value.strip()
        if len(cleaned) > 4000:
            raise ValueError(f"{field_name} is too long")
        payload[field_name] = cleaned
    return payload


def _public_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


def _private_character(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "owner_id": row["owner_id"],
        "name": row["name"],
        "profile": row["profile"],
        "personality": row["personality"],
        "speaking_style": row["speaking_style"],
        "boundaries": row["boundaries"],
        "welcome_description": row["welcome_description"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "is_builtin": False,
        "is_editable": True,
    }


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value.encode("ascii"))
