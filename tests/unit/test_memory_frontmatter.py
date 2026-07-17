import pytest


VALID_MARKDOWN = """---
name: 用户偏好
description: 用户长期稳定的交互偏好
type: preference
keywords:
  - 严谨
  - 简短
priority: 5
scope: character
auto_created: true
---
# 用户偏好

- 用户希望回答直接、严谨。
"""


def test_parse_frontmatter_returns_metadata_and_authoritative_body() -> None:
    frontmatter = _frontmatter_module()

    data, body = frontmatter.parse_frontmatter(VALID_MARKDOWN)

    assert data["name"] == "用户偏好"
    assert data["keywords"] == ["严谨", "简短"]
    assert body.startswith("# 用户偏好")
    assert "用户希望回答直接" in body


def test_parse_frontmatter_without_block_returns_empty_metadata() -> None:
    frontmatter = _frontmatter_module()

    data, body = frontmatter.parse_frontmatter("# Plain Memory\n\n- Keep this body")

    assert data == {}
    assert body == "# Plain Memory\n\n- Keep this body"


def test_validate_topic_frontmatter_accepts_required_schema() -> None:
    frontmatter = _frontmatter_module()
    data, _ = frontmatter.parse_frontmatter(VALID_MARKDOWN)

    validated = frontmatter.validate_topic_frontmatter(data)

    assert validated["type"] == "preference"
    assert validated["priority"] == 5
    assert validated["keywords"] == ["严谨", "简短"]


def test_validate_topic_frontmatter_rejects_missing_required_fields() -> None:
    frontmatter = _frontmatter_module()
    data, _ = frontmatter.parse_frontmatter(VALID_MARKDOWN)
    data.pop("keywords")

    with pytest.raises(ValueError, match="keywords"):
        frontmatter.validate_topic_frontmatter(data)


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("name", ""),
        ("description", ""),
        ("type", "temporary"),
        ("keywords", "严谨"),
        ("priority", 6),
    ],
)
def test_validate_topic_frontmatter_rejects_invalid_fields(
    field_name: str,
    bad_value: object,
) -> None:
    frontmatter = _frontmatter_module()
    data, _ = frontmatter.parse_frontmatter(VALID_MARKDOWN)
    data[field_name] = bad_value

    with pytest.raises(ValueError, match=field_name):
        frontmatter.validate_topic_frontmatter(data)


def _frontmatter_module():
    try:
        from app.memory import frontmatter
    except ModuleNotFoundError as exc:
        raise AssertionError("app.memory.frontmatter is missing") from exc
    return frontmatter
