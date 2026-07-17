"""Small synchronous event bus for local observability."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

EventHandler = Callable[[dict[str, Any]], None]
_SUBSCRIBERS: dict[str, list[EventHandler]] = {}


def subscribe(event_name: str, handler: EventHandler) -> None:
    if not isinstance(event_name, str) or not event_name.strip():
        raise ValueError("event_name must be a non-empty string")
    if not callable(handler):
        raise TypeError("handler must be callable")
    _SUBSCRIBERS.setdefault(event_name.strip(), []).append(handler)


def publish(event_name: str, payload: dict[str, Any]) -> None:
    for handler in list(_SUBSCRIBERS.get(event_name, [])):
        try:
            handler(dict(payload))
        except Exception:
            continue


def clear_subscribers() -> None:
    _SUBSCRIBERS.clear()

