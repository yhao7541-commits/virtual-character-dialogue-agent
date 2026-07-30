"""Markdown frontmatter parsing and validation for memory topics."""

from __future__ import annotations

from typing import Any

import yaml

REQUIRED_TOPIC_FIELDS = ("name", "description", "type", "keywords", "priority")
MEMORY_TYPES = {"profile", "preference", "project", "event", "relationship", "boundary"}


def parse_frontmatter(markdown: str) -> tuple[dict[str, Any], str]:
    if not isinstance(markdown, str):
        raise ValueError("markdown must be a string")

    text = markdown.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text

    marker_index = text.find("\n---", 4)
    if marker_index == -1:
        raise ValueError("frontmatter closing marker is missing")

    raw_frontmatter = text[4:marker_index]
    body_start = marker_index + len("\n---")
    if body_start < len(text) and text[body_start] == "\n":
        body_start += 1

    data = yaml.safe_load(raw_frontmatter) or {}
    if not isinstance(data, dict):
        raise ValueError("frontmatter must be a mapping")
    return data, text[body_start:]


def validate_topic_frontmatter(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("topic frontmatter must be a mapping")

    missing = [field for field in REQUIRED_TOPIC_FIELDS if field not in data]
    if missing:
        raise ValueError(f"missing topic frontmatter fields: {', '.join(missing)}")

    validated = dict(data)
    validated["name"] = _required_string(data["name"], "name")
    validated["description"] = _required_string(data["description"], "description")
    validated["type"] = _memory_type(data["type"])
    validated["keywords"] = _keywords(data["keywords"])
    validated["priority"] = _priority(data["priority"])
    return validated


def format_frontmatter(data: dict[str, Any], body: str) -> str:
    validated = validate_topic_frontmatter(data)
    del validated
    if not isinstance(body, str) or not body.strip():
        raise ValueError("memory content must be a non-empty string")
    raw_frontmatter = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
    ).strip()
    return f"---\n{raw_frontmatter}\n---\n{body.strip()}\n"


def _required_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _memory_type(value: Any) -> str:
    memory_type = _required_string(value, "type")
    if memory_type not in MEMORY_TYPES:
        raise ValueError(f"type must be one of {', '.join(sorted(MEMORY_TYPES))}")
    return memory_type


def _keywords(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("keywords must be a list of strings")

    keywords = [_required_string(item, "keywords") for item in value]
    if not keywords:
        raise ValueError("keywords must contain at least one item")
    return keywords


def _priority(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("priority must be an integer from 1 to 5")
    if value < 1 or value > 5:
        raise ValueError("priority must be an integer from 1 to 5")
    return value
