"""Deterministic first-pass memory extraction and filtering."""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.llm.llm_client import BaseLLMClient
from app.memory.frontmatter import MEMORY_TYPES

LOW_VALUE_MESSAGES = {"哈哈", "继续", "嗯", "好", "今天有点累"}
SENSITIVE_PATTERNS = (
    re.compile(r"1[3-9]\d{9}"),
    re.compile(r"手机号|电话|身份证|住址|地址|银行卡"),
)
MEMORY_TYPE_ALIASES = {
    "user_preference": "preference",
    "personal_preference": "preference",
    "food_preference": "preference",
    "user_profile": "profile",
}
DEFAULT_TOPIC_HINTS = {
    "profile": "用户身份",
    "preference": "用户偏好",
    "project": "本地 Agent 项目",
    "event": "事件记忆",
    "relationship": "关系记忆",
    "boundary": "边界记忆",
}
IMPORTANCE_LEVELS = {
    "low": 3,
    "medium": 4,
    "high": 5,
}
CONFIDENCE_LEVELS = {
    "low": 0.75,
    "medium": 0.85,
    "high": 0.9,
}


def extract_memories(
    user_message: str,
    assistant_reply: str,
    llm_client: BaseLLMClient | None = None,
) -> list[dict[str, Any]]:
    return extract_memories_with_report(user_message, assistant_reply, llm_client=llm_client)[
        "candidates"
    ]


def extract_memories_with_report(
    user_message: str,
    assistant_reply: str,
    llm_client: BaseLLMClient | None = None,
) -> dict[str, Any]:
    if llm_client is not None:
        model = _memory_model_name(llm_client)
        try:
            llm_candidates = _extract_memories_with_llm(user_message, assistant_reply, llm_client)
        except Exception as exc:
            rule_candidates = extract_memories_by_rules(user_message, assistant_reply)
            return {
                "candidates": rule_candidates,
                "report": {
                    "extractor": "rules",
                    "model": model,
                    "fallback_used": True,
                    "fallback_reason": "llm_error",
                    "llm_error": type(exc).__name__,
                    "llm_candidate_count": 0,
                    "candidate_count": len(rule_candidates),
                },
            }

        if llm_candidates:
            return {
                "candidates": llm_candidates,
                "report": {
                    "extractor": "llm",
                    "model": model,
                    "fallback_used": False,
                    "llm_candidate_count": len(llm_candidates),
                    "candidate_count": len(llm_candidates),
                },
            }

        rule_candidates = extract_memories_by_rules(user_message, assistant_reply)
        return {
            "candidates": rule_candidates,
            "report": {
                "extractor": "rules",
                "model": model,
                "fallback_used": True,
                "fallback_reason": "llm_no_candidates",
                "llm_candidate_count": 0,
                "candidate_count": len(rule_candidates),
            },
        }

    candidates = extract_memories_by_rules(user_message, assistant_reply)
    return {
        "candidates": candidates,
        "report": {
            "extractor": "rules",
            "fallback_used": False,
            "candidate_count": len(candidates),
        },
    }


def extract_memories_by_rules(user_message: str, assistant_reply: str) -> list[dict[str, Any]]:
    del assistant_reply
    message = user_message.strip()
    if _is_low_value_message(message) or _contains_sensitive(message):
        return []

    explicit_content = _explicit_memory_content(message)
    if explicit_content:
        memory_type, topic_hint = _classify_memory(explicit_content)
        return [
            {
                "memory_type": memory_type,
                "content": _normalize_content(explicit_content, memory_type),
                "importance": 5,
                "confidence": 0.95,
                "topic_hint": topic_hint,
            }
        ]

    if _looks_like_stable_preference(message):
        return [
            {
                "memory_type": "preference",
                "content": _normalize_content(message, "preference"),
                "importance": 4,
                "confidence": 0.85,
                "topic_hint": "用户偏好",
            }
        ]

    return []


def _extract_memories_with_llm(
    user_message: str,
    assistant_reply: str,
    llm_client: BaseLLMClient,
) -> list[dict[str, Any]]:
    reply = llm_client.generate(_memory_extraction_messages(user_message, assistant_reply))
    payload = json.loads(_json_payload(reply))

    if not isinstance(payload, list):
        return []

    candidates = []
    for item in payload:
        candidate = _normalize_llm_candidate(item)
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def should_save_memory(candidate: dict[str, Any]) -> bool:
    if not isinstance(candidate, dict):
        return False

    memory_type = candidate.get("memory_type")
    content = candidate.get("content")
    importance = candidate.get("importance")
    confidence = candidate.get("confidence")

    if memory_type not in MEMORY_TYPES:
        return False
    if not isinstance(content, str) or not content.strip():
        return False
    if _looks_like_question_like_memory(content):
        return False
    if _contains_sensitive(content) and not candidate.get("explicit_sensitive"):
        return False
    if not isinstance(importance, int | float) or importance < 3:
        return False
    if not isinstance(confidence, int | float) or confidence < 0.75:
        return False
    return True


def _memory_extraction_messages(user_message: str, assistant_reply: str):
    return [
        SystemMessage(
            content=(
                "你是长期记忆抽取器。只保存稳定、明确、未来多次有用的信息。"
                "不要保存寒暄、短期情绪、一次性任务细节、模型推测、或敏感个人信息。"
                "用户明确表达的稳定偏好、习惯、边界必须抽取，尤其是包含“我喜欢”、"
                "“我不喜欢”、“我希望”、“请记住”的陈述。"
                "只输出 JSON 数组，不要 Markdown。每项字段必须是："
                "memory_type、content、importance、confidence、topic_hint。"
                "memory_type 只能使用 profile、preference、project、event、relationship、boundary。"
                "分类定义：profile：用户身份、背景、称呼等稳定事实；"
                "preference：用户喜欢、不喜欢、希望或偏好的长期习惯和选择；"
                "project：用户长期项目、架构、技术决策和工作上下文；"
                "event：有明确时间或阶段的事件、安排、里程碑；"
                "relationship：用户提到的稳定人物关系；"
                "boundary：用户明确拒绝、禁止、不希望发生的互动边界。"
                "不要把喜欢、游戏、饮食等偏好归为 profile；"
                "不要把明确的不要、别、禁止归为 preference。"
                "importance 必须是 1 到 5 的数字；confidence 必须是 0 到 1 的数字。"
                "示例：用户输入：我喜欢吃西瓜。输出："
                '[{"memory_type":"preference","content":"用户喜欢吃西瓜",'
                '"importance":4,"confidence":0.9,"topic_hint":"用户偏好"}]。'
            )
        ),
        HumanMessage(
            content="\n".join(
                [
                    "请抽取下面这轮对话中值得长期保存的记忆。",
                    f"用户输入：{user_message.strip()}",
                    f"助手回复：{assistant_reply.strip()}",
                ]
            )
        ),
    ]


def _memory_model_name(llm_client: BaseLLMClient) -> str:
    model = getattr(llm_client, "model", None)
    if isinstance(model, str) and model.strip():
        return model.strip()
    return llm_client.__class__.__name__


def _normalize_llm_candidate(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None

    memory_type = _normalize_memory_type(item.get("memory_type"))
    content = _clean(item.get("content"))
    if memory_type not in MEMORY_TYPES or not content:
        return None
    memory_type = _correct_memory_type(content, memory_type)

    importance = _number_or_level(item.get("importance"), default=0, levels=IMPORTANCE_LEVELS)
    confidence = _number_or_level(
        item.get("confidence"), default=0.0, levels=CONFIDENCE_LEVELS
    )
    return {
        "memory_type": memory_type,
        "content": content,
        "importance": int(importance),
        "confidence": float(confidence),
        "topic_hint": _correct_topic_hint(_clean(item.get("topic_hint")), memory_type),
    }


def _json_payload(reply: str) -> str:
    text = reply.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    return text


def _explicit_memory_content(message: str) -> str:
    for marker in ("请记住：", "请记住:", "记住：", "记住:"):
        if marker in message:
            return message.split(marker, 1)[1].strip()
    return ""


def _classify_memory(content: str) -> tuple[str, str]:
    if any(keyword in content for keyword in ("项目", "架构", "Agent", "长期记忆")):
        return "project", "本地 Agent 项目"
    if _looks_like_boundary(content):
        return "boundary", "边界记忆"
    if any(keyword in content for keyword in ("希望", "喜欢", "偏好", "风格", "严谨")):
        return "preference", "用户偏好"
    return "profile", "用户身份"


def _correct_memory_type(content: str, memory_type: str) -> str:
    classified_type, _ = _classify_memory(content)
    if classified_type in {"preference", "boundary", "project"}:
        return classified_type
    return memory_type


def _correct_topic_hint(topic_hint: str, memory_type: str) -> str:
    expected = DEFAULT_TOPIC_HINTS.get(memory_type, "")
    if not topic_hint:
        return expected
    if memory_type == "preference" and topic_hint in {"用户身份", "边界记忆"}:
        return expected
    if memory_type == "boundary" and topic_hint != expected:
        return expected
    if memory_type == "project" and topic_hint in {"用户身份", "用户偏好", "边界记忆"}:
        return expected
    return topic_hint


def _normalize_content(content: str, memory_type: str) -> str:
    normalized = content.strip()
    if normalized.startswith("我希望"):
        normalized = "用户希望" + normalized.removeprefix("我希望")
    elif normalized.startswith("我喜欢"):
        normalized = "用户喜欢" + normalized.removeprefix("我喜欢")
    elif normalized.startswith("我不喜欢"):
        normalized = "用户不喜欢" + normalized.removeprefix("我不喜欢")
    elif memory_type == "project" and not normalized.startswith("用户"):
        normalized = f"用户{normalized}"
    return normalized


def _looks_like_stable_preference(message: str) -> bool:
    if _looks_like_question(message):
        return False
    return any(keyword in message for keyword in ("我希望", "我喜欢", "我不喜欢", "请用"))


def _looks_like_boundary(content: str) -> bool:
    compact = content.strip()
    return any(
        keyword in compact
        for keyword in (
            "我不希望",
            "用户不希望",
            "请不要",
            "不要叫",
            "不要称呼",
            "不要再",
            "别叫",
            "禁止",
            "边界",
        )
    )


def _is_low_value_message(message: str) -> bool:
    compact = message.strip().strip("。！？!?，, ")
    return compact in LOW_VALUE_MESSAGES


def _contains_sensitive(message: str) -> bool:
    return any(pattern.search(message) for pattern in SENSITIVE_PATTERNS)


def _looks_like_question(message: str) -> bool:
    compact = message.strip()
    return compact.endswith(("?", "？")) or any(
        keyword in compact for keyword in ("什么", "啥", "哪个", "哪些", "吗", "呢")
    )


def _looks_like_question_like_memory(content: str) -> bool:
    compact = content.strip()
    return compact.endswith(("?", "？")) or any(
        keyword in compact
        for keyword in ("询问", "想知道", "什么", "啥", "哪个", "哪些", "吗", "呢")
    )


def _number(value: Any, *, default: float) -> float:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return default


def _number_or_level(value: Any, *, default: float, levels: dict[str, float]) -> float:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in levels:
            return float(levels[normalized])
    return default


def _normalize_memory_type(value: Any) -> str:
    memory_type = _clean(value)
    return MEMORY_TYPE_ALIASES.get(memory_type, memory_type)


def _clean(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""
