"""Harness dataset loading and validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REQUIRED_CASE_FIELDS = ("id", "description", "character_id", "expected")


def load_cases(path: Path) -> list[dict[str, Any]]:
    try:
        raw_cases = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Failed to parse harness dataset {path}") from exc

    if not isinstance(raw_cases, list):
        raise ValueError(f"Harness dataset {path} must contain a list of cases")

    cases = []
    for raw_case in raw_cases:
        try:
            validate_case(raw_case)
        except ValueError as exc:
            case_id = raw_case.get("id", "<missing>") if isinstance(raw_case, dict) else "<invalid>"
            raise ValueError(f"{path}: case {case_id}: {exc}") from exc
        cases.append(raw_case)
    return cases


def validate_case(case: dict[str, Any]) -> None:
    if not isinstance(case, dict):
        raise ValueError("case must be a mapping")

    case_id = case.get("id", "<missing>")
    missing = [
        field_name
        for field_name in REQUIRED_CASE_FIELDS
        if field_name not in case or not _present(case[field_name])
    ]
    if "user" not in case and "turns" not in case:
        missing.append("user or turns")
    if missing:
        raise ValueError(f"case {case_id} missing required fields: {', '.join(missing)}")


def _present(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    return value is not None

