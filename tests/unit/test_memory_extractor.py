from langchain_core.messages import HumanMessage, SystemMessage


def test_extract_memories_keeps_stable_preferences() -> None:
    memory_extractor = _memory_extractor()
    candidates = memory_extractor.extract_memories(
        "请记住：我希望技术讨论直接、严谨，不要盲目附和。",
        "我会按这个偏好回应。",
    )

    assert candidates == [
        {
            "memory_type": "preference",
            "content": "用户希望技术讨论直接、严谨，不要盲目附和。",
            "importance": 5,
            "confidence": 0.95,
            "topic_hint": "用户偏好",
        }
    ]
    assert memory_extractor.should_save_memory(candidates[0]) is True


def test_extract_memories_uses_llm_candidates_when_available() -> None:
    memory_extractor = _memory_extractor()
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"preference","content":"用户喜欢吃西瓜",'
        '"importance":4,"confidence":0.9,"topic_hint":"用户偏好"}]'
    )

    candidates = memory_extractor.extract_memories(
        "我喜欢吃西瓜",
        "我记住了。",
        llm_client=llm_client,
    )

    assert candidates == [
        {
            "memory_type": "preference",
            "content": "用户喜欢吃西瓜",
            "importance": 4,
            "confidence": 0.9,
            "topic_hint": "用户偏好",
        }
    ]
    assert len(llm_client.calls) == 1
    assert isinstance(llm_client.calls[0][0], SystemMessage)
    assert isinstance(llm_client.calls[0][1], HumanMessage)


def test_extract_memories_with_report_describes_llm_extraction() -> None:
    memory_extractor = _memory_extractor()
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"preference","content":"用户喜欢打游戏",'
        '"importance":4,"confidence":0.9,"topic_hint":"用户偏好"}]'
    )
    llm_client.model = "deepseek-v4"

    result = memory_extractor.extract_memories_with_report(
        "我喜欢打游戏",
        "我记住了。",
        llm_client=llm_client,
    )

    assert result["candidates"][0]["content"] == "用户喜欢打游戏"
    assert result["report"] == {
        "extractor": "llm",
        "model": "deepseek-v4",
        "fallback_used": False,
        "llm_candidate_count": 1,
        "candidate_count": 1,
    }


def test_extract_memories_normalizes_deepseek_level_fields() -> None:
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"user_preference","content":"用户喜欢吃西瓜",'
        '"importance":"medium","confidence":"high","topic_hint":"食物偏好"}]'
    )

    result = _memory_extractor().extract_memories_with_report(
        "我喜欢吃西瓜",
        "我记住了。",
        llm_client=llm_client,
    )

    assert result["report"]["extractor"] == "llm"
    assert result["candidates"] == [
        {
            "memory_type": "preference",
            "content": "用户喜欢吃西瓜",
            "importance": 4,
            "confidence": 0.9,
            "topic_hint": "食物偏好",
        }
    ]
    assert _memory_extractor().should_save_memory(result["candidates"][0]) is True


def test_extract_memories_corrects_obvious_llm_preference_misclassification() -> None:
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"profile","content":"用户喜欢玩三国杀",'
        '"importance":4,"confidence":0.9,"topic_hint":"用户身份"}]'
    )

    result = _memory_extractor().extract_memories_with_report(
        "我喜欢玩三国杀",
        "我记住了。",
        llm_client=llm_client,
    )

    assert result["candidates"] == [
        {
            "memory_type": "preference",
            "content": "用户喜欢玩三国杀",
            "importance": 4,
            "confidence": 0.9,
            "topic_hint": "用户偏好",
        }
    ]


def test_extract_memories_corrects_obvious_llm_boundary_misclassification() -> None:
    llm_client = RecordingMemoryLLM(
        '[{"memory_type":"preference","content":"用户不希望被叫老板",'
        '"importance":5,"confidence":0.92,"topic_hint":"用户偏好"}]'
    )

    result = _memory_extractor().extract_memories_with_report(
        "以后不要叫我老板",
        "好的。",
        llm_client=llm_client,
    )

    assert result["candidates"] == [
        {
            "memory_type": "boundary",
            "content": "用户不希望被叫老板",
            "importance": 5,
            "confidence": 0.92,
            "topic_hint": "边界记忆",
        }
    ]


def test_memory_extraction_prompt_requires_preference_extraction_and_numeric_scores() -> None:
    system_message = _memory_extractor()._memory_extraction_messages(
        "我喜欢吃西瓜",
        "我记住了。",
    )[0]

    assert "我喜欢" in system_message.content
    assert "必须抽取" in system_message.content
    assert "用户输入：我喜欢吃西瓜" in system_message.content
    assert "用户喜欢吃西瓜" in system_message.content
    assert "importance 必须是 1 到 5 的数字" in system_message.content
    assert "confidence 必须是 0 到 1 的数字" in system_message.content
    assert "preference：用户喜欢、不喜欢、希望或偏好的长期习惯和选择" in system_message.content
    assert "boundary：用户明确拒绝、禁止、不希望发生的互动边界" in system_message.content


def test_extract_memories_falls_back_to_rules_when_llm_fails() -> None:
    memory_extractor = _memory_extractor()
    llm_client = FailingMemoryLLM()

    candidates = memory_extractor.extract_memories(
        "我喜欢吃西瓜",
        "我记住了。",
        llm_client=llm_client,
    )

    assert candidates == [
        {
            "memory_type": "preference",
            "content": "用户喜欢吃西瓜",
            "importance": 4,
            "confidence": 0.85,
            "topic_hint": "用户偏好",
        }
    ]


def test_extract_memories_with_report_records_rule_fallback_reason() -> None:
    result = _memory_extractor().extract_memories_with_report(
        "我喜欢打游戏",
        "我记住了。",
        llm_client=FailingMemoryLLM(),
    )

    assert result["candidates"][0]["content"] == "用户喜欢打游戏"
    assert result["report"]["extractor"] == "rules"
    assert result["report"]["fallback_used"] is True
    assert result["report"]["fallback_reason"] == "llm_error"
    assert result["report"]["llm_error"] == "RuntimeError"


def test_extract_memories_rule_fallback_skips_preference_questions() -> None:
    assert (
        _memory_extractor().extract_memories(
            "我喜欢吃什么",
            "我不知道你喜欢吃什么。",
            llm_client=FailingMemoryLLM(),
        )
        == []
    )


def test_should_save_memory_rejects_question_like_llm_candidate() -> None:
    assert (
        _memory_extractor().should_save_memory(
            {
                "memory_type": "preference",
                "content": "用户询问自己喜欢什么。",
                "importance": 5,
                "confidence": 0.99,
                "topic_hint": "用户偏好",
            }
        )
        is False
    )


def test_extract_memories_skips_low_value_chat() -> None:
    assert _memory_extractor().extract_memories("哈哈，继续", "好的。") == []
    assert _memory_extractor().extract_memories("今天有点累", "早点休息。") == []


def test_should_save_memory_rejects_sensitive_candidate_by_default() -> None:
    assert (
        _memory_extractor().should_save_memory(
            {
                "memory_type": "profile",
                "content": "用户手机号是 13800000000。",
                "importance": 5,
                "confidence": 0.99,
                "topic_hint": "用户身份",
            }
        )
        is False
    )


def _memory_extractor():
    try:
        from app.memory import memory_extractor
    except ImportError as exc:
        raise AssertionError("app.memory.memory_extractor is missing") from exc
    return memory_extractor


class RecordingMemoryLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls = []

    def generate(self, messages):
        self.calls.append(messages)
        return self.reply


class FailingMemoryLLM:
    def generate(self, messages):
        raise RuntimeError("memory extraction unavailable")
