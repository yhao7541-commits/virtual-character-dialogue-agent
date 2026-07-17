from pathlib import Path

import pytest

from harness.datasets import load_cases, validate_case


DATASET_FILES = [
    "memory_cases.yaml",
    "rag_cases.yaml",
    "persona_cases.yaml",
    "skill_routing_cases.yaml",
    "safety_cases.yaml",
]


def test_harness_datasets_load_and_validate() -> None:
    for filename in DATASET_FILES:
        cases = load_cases(Path("harness/datasets") / filename)
        assert cases, f"{filename} should contain at least one case"
        for case in cases:
            validate_case(case)


def test_validate_case_reports_case_id_for_missing_fields() -> None:
    with pytest.raises(ValueError, match="bad_case.*expected"):
        validate_case(
            {
                "id": "bad_case",
                "description": "missing expected",
                "character_id": "character_001",
                "user": "你好",
            }
        )


def test_load_cases_reports_file_path_for_yaml_errors(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("not: [valid", encoding="utf-8")

    with pytest.raises(ValueError, match="broken.yaml"):
        load_cases(path)

