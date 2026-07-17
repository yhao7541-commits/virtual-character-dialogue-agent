import pytest
from pydantic import ValidationError

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HarnessRunResult,
    MemoryItem,
    RetrievedChunk,
    SkillTraceItem,
)


def test_chat_request_accepts_required_fields_and_defaults_conversation_id() -> None:
    request = ChatRequest.model_validate(
        {
            "user_id": " local_user ",
            "character_id": " character_001 ",
            "message": " hello ",
        }
    )

    assert request.user_id == "local_user"
    assert request.character_id == "character_001"
    assert request.conversation_id is None
    assert request.message == "hello"


def test_chat_request_reports_missing_required_fields() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChatRequest.model_validate({})

    missing_fields = {error["loc"][0] for error in exc_info.value.errors()}

    assert {"user_id", "character_id", "message"} <= missing_fields
    assert "user_id" in str(exc_info.value)
    assert "character_id" in str(exc_info.value)
    assert "message" in str(exc_info.value)


def test_chat_request_rejects_blank_required_strings() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChatRequest.model_validate(
            {
                "user_id": " ",
                "character_id": "character_001",
                "message": "",
            }
        )

    invalid_fields = {error["loc"][0] for error in exc_info.value.errors()}

    assert {"user_id", "message"} <= invalid_fields


def test_chat_response_validates_nested_public_types_and_defaults() -> None:
    response = ChatResponse.model_validate(
        {
            "reply": "你好，我在。",
            "rag_chunks": [{"content": "角色设定片段", "source": "profile", "score": 0.92}],
            "memory_updates": {"created": ["mem_001"]},
            "trace": [
                {
                    "skill": "rag.search",
                    "status": "ok",
                    "latency_ms": 18,
                    "summary": {"chunks": 1},
                }
            ],
        }
    )

    assert response.rag_used is False
    assert response.rag_chunks == [
        RetrievedChunk(content="角色设定片段", source="profile", score=0.92)
    ]
    assert response.memory_updates == {"created": ["mem_001"]}
    assert response.trace == [
        SkillTraceItem(
            skill="rag.search",
            status="ok",
            latency_ms=18,
            summary={"chunks": 1},
        )
    ]


def test_response_collection_defaults_are_independent() -> None:
    first = ChatResponse(reply="第一条回复")
    second = ChatResponse(reply="第二条回复")

    first.rag_chunks.append(RetrievedChunk(content="只属于第一条"))
    first.trace.append(SkillTraceItem(skill="mock", status="ok", latency_ms=1))
    first.memory_updates["created"] = ["mem_001"]

    assert second.rag_chunks == []
    assert second.trace == []
    assert second.memory_updates == {}


def test_skill_trace_status_is_limited_to_public_states() -> None:
    with pytest.raises(ValidationError):
        SkillTraceItem(skill="rag.search", status="running", latency_ms=0)


def test_memory_item_and_harness_result_expose_public_contracts() -> None:
    memory = MemoryItem.model_validate(
        {
            "id": "mem_001",
            "user_id": "local_user",
            "memory_type": "project",
            "content": "用户正在做本地 Agent 项目。",
        }
    )
    harness_result = HarnessRunResult.model_validate(
        {
            "run_id": "run_001",
            "suite_name": "all",
            "score": 0.87,
            "report": {"persona_score": 0.9},
        }
    )

    assert memory.character_id is None
    assert memory.importance == 3
    assert memory.confidence == 1.0
    assert harness_result.failed_cases == []
