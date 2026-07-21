from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.companion.names import normalize_companion_name


FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "companion_name_vectors.json"
NAME_VECTORS = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_shared_vectors_cover_required_unicode_categories() -> None:
    categories = {case["category"] for case in NAME_VECTORS}

    assert {
        "ascii",
        "chinese",
        "emoji",
        "combining",
        "zwj",
        "full_width",
        "control",
        "invisible",
    } <= categories


@pytest.mark.parametrize("case", NAME_VECTORS, ids=lambda case: case["description"])
def test_normalize_companion_name_matches_shared_vectors(case: dict[str, object]) -> None:
    expected_error = case["error"]

    if expected_error is not None:
        with pytest.raises(ValueError, match=f"^{expected_error}$"):
            normalize_companion_name(str(case["input"]))
        return

    assert normalize_companion_name(str(case["input"])) == case["normalized"]
