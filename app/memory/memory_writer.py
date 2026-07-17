"""Write filtered memory candidates into Markdown topic files."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.llm.llm_client import BaseLLMClient
from app.memory.file_store import ensure_memory_layout, memory_root, read_memory_index
from app.memory.frontmatter import parse_frontmatter
from app.memory.keyword_utils import extract_recall_keywords
from app.memory.memory_extractor import extract_memories_with_report, should_save_memory
from app.memory.memory_manager import load_index, rebuild_index

AUTO_CREATE_CONFIDENCE = 0.85
AUTO_CREATE_IMPORTANCE = 4
COMMON_AUTO_CREATE_TYPES = {"profile", "preference", "boundary"}
WEAK_TOPIC_KEYWORDS = {
    "用户",
    "记忆",
    "长期记忆",
    "用户身份",
    "用户偏好",
    "项目记忆",
    "事件记忆",
    "关系记忆",
    "边界记忆",
    "偏好",
    "喜欢",
    "不喜欢",
    "希望",
    "不要",
    "回答",
    "风格",
}


def match_topic(candidate: dict[str, Any], topics: list[dict[str, Any]]) -> dict[str, Any] | None:
    topic_hint = _clean(candidate.get("topic_hint"))
    memory_type = _clean(candidate.get("memory_type"))
    content = _clean(candidate.get("content"))

    for topic in topics:
        name = _clean(topic.get("name"))
        if topic_hint and topic_hint == name:
            return topic

    for topic in topics:
        if memory_type and topic.get("type") == memory_type:
            keywords = topic.get("keywords", [])
            if any(_is_strong_keyword(keyword) and keyword in content for keyword in keywords):
                return topic
    return None


def write_candidate(user_id: str, character_id: str, candidate: dict[str, Any]) -> dict[str, Any]:
    ensure_memory_layout(user_id, character_id)
    if not should_save_memory(candidate):
        return {"status": "skipped", "reason": "candidate did not pass memory filters"}

    index = load_index(user_id, character_id)
    topic = match_topic(candidate, index.get("topics", []))
    if topic is not None:
        result = _append_to_topic(user_id, character_id, topic, candidate)
        rebuild_index(user_id, character_id)
        return result

    if not _can_auto_create(candidate):
        return {"status": "skipped", "reason": "no matching topic and auto-create criteria not met"}

    result = _create_topic(user_id, character_id, candidate)
    rebuild_index(user_id, character_id)
    return result


def write_from_turn(
    user_id: str,
    character_id: str,
    user_message: str,
    assistant_reply: str,
    llm_client: BaseLLMClient | None = None,
    *,
    include_report: bool = False,
) -> dict[str, Any]:
    saved = []
    skipped = []
    extraction = extract_memories_with_report(user_message, assistant_reply, llm_client=llm_client)
    for candidate in extraction["candidates"]:
        result = write_candidate(user_id, character_id, candidate)
        if result["status"] in {"created", "updated"}:
            saved.append(result)
        else:
            skipped.append(_with_candidate(result, candidate))
    updates: dict[str, Any] = {"saved": saved, "skipped": skipped}
    if include_report:
        updates["extract_report"] = extraction["report"]
    return updates


def _append_to_topic(
    user_id: str,
    character_id: str,
    topic: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    root = memory_root(user_id, character_id)
    topic_path = root / topic["path"]
    data, body = parse_frontmatter(topic_path.read_text(encoding="utf-8"))
    content = _clean(candidate["content"])
    if content in body:
        return {"status": "skipped", "reason": "duplicate memory", "topic_path": topic["path"]}

    updated_body = body.rstrip() + f"\n- {content}\n"
    data["description"] = _description(candidate)
    data["keywords"] = _merge_keywords(data.get("keywords", []), _keywords(candidate, data["name"]))
    data["updated_at"] = _now()
    topic_path.write_text(_format_topic_markdown(data, updated_body), encoding="utf-8")
    return {"status": "updated", "topic_path": topic["path"]}


def _create_topic(user_id: str, character_id: str, candidate: dict[str, Any]) -> dict[str, Any]:
    root = memory_root(user_id, character_id)
    topic_name = _clean(candidate.get("topic_hint")) or _type_name(candidate["memory_type"])
    topic_path = _available_topic_path(root, topic_name, candidate["memory_type"])
    now = _now()
    data = {
        "name": topic_name,
        "description": _description(candidate),
        "type": candidate["memory_type"],
        "keywords": _keywords(candidate, topic_name),
        "priority": int(candidate["importance"]),
        "scope": "character",
        "auto_created": True,
        "created_at": now,
        "updated_at": now,
    }
    body = f"# {topic_name}\n\n- {_clean(candidate['content'])}\n"
    topic_path.write_text(_format_topic_markdown(data, body), encoding="utf-8")
    relative_path = topic_path.relative_to(root).as_posix()
    _ensure_memory_index_entry(user_id, character_id, relative_path, data["description"])
    return {"status": "created", "topic_path": relative_path}


def _can_auto_create(candidate: dict[str, Any]) -> bool:
    memory_type = _clean(candidate.get("memory_type"))
    if memory_type in COMMON_AUTO_CREATE_TYPES:
        return True
    return (
        float(candidate.get("confidence", 0.0)) >= AUTO_CREATE_CONFIDENCE
        and int(candidate.get("importance", 0)) >= AUTO_CREATE_IMPORTANCE
        and memory_type != ""
    )


def _with_candidate(result: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    return {**result, "candidate": _public_candidate(candidate)}


def _public_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    public = {}
    for key in ("memory_type", "content", "importance", "confidence", "topic_hint"):
        if key in candidate:
            public[key] = candidate[key]
    return public


def _available_topic_path(root, topic_name: str, memory_type: str):
    topics_dir = root / "topics"
    base_slug = _slugify(topic_name) or _slugify(memory_type) or "memory"
    candidate = topics_dir / f"{base_slug}.md"
    suffix = 2
    while candidate.exists():
        candidate = topics_dir / f"{base_slug}-{suffix}.md"
        suffix += 1
    return candidate


def _format_topic_markdown(data: dict[str, Any], body: str) -> str:
    lines = [
        "---",
        f"name: {data['name']}",
        f"description: {data['description']}",
        f"type: {data['type']}",
        "keywords:",
        *[f"  - {keyword}" for keyword in data.get("keywords", [])],
        f"priority: {data['priority']}",
    ]
    for field_name in ("scope", "auto_created", "created_at", "updated_at"):
        if field_name in data:
            value = data[field_name]
            if isinstance(value, bool):
                value = str(value).lower()
            lines.append(f"{field_name}: {value}")
    lines.extend(["---", body.strip(), ""])
    return "\n".join(lines)


def _ensure_memory_index_entry(
    user_id: str,
    character_id: str,
    topic_path: str,
    description: str,
) -> None:
    root = memory_root(user_id, character_id)
    memory_index = read_memory_index(user_id, character_id)
    if topic_path in memory_index:
        return
    updated = memory_index.rstrip() + f"\n- `{topic_path}`：{description}\n"
    (root / "memory.md").write_text(updated, encoding="utf-8")


def _keywords(candidate: dict[str, Any], topic_name: str) -> list[str]:
    keywords = [topic_name, _type_name(candidate["memory_type"])]
    for token in extract_recall_keywords(_clean(candidate.get("content"))):
        if token not in keywords:
            keywords.append(token)
    return keywords


def _merge_keywords(existing: Any, incoming: list[str]) -> list[str]:
    keywords = [keyword for keyword in existing if isinstance(keyword, str) and keyword.strip()]
    for keyword in incoming:
        if keyword not in keywords:
            keywords.append(keyword)
    return keywords


def _is_strong_keyword(keyword: Any) -> bool:
    cleaned = _clean(keyword)
    return cleaned != "" and cleaned not in WEAK_TOPIC_KEYWORDS


def _description(candidate: dict[str, Any]) -> str:
    content = _clean(candidate["content"])
    return content[:80]


def _type_name(memory_type: str) -> str:
    return {
        "profile": "用户身份",
        "preference": "用户偏好",
        "project": "项目记忆",
        "event": "事件记忆",
        "relationship": "关系记忆",
        "boundary": "边界记忆",
    }.get(memory_type, "长期记忆")


def _slugify(value: str) -> str:
    parts = re.findall(r"[A-Za-z0-9]+", value.lower())
    return "-".join(parts)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _clean(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""
