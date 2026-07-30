"""Per-user locks shared by account deletion and background work."""

from __future__ import annotations

import threading

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def account_lock(user_id: str) -> threading.RLock:
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(user_id.strip(), threading.RLock())
