"""Shared API request and response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RetrievedChunk(APIModel):
    content: str = Field(..., min_length=1)
    source: str | None = None
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillTraceItem(APIModel):
    skill: str = Field(..., min_length=1)
    status: Literal["ok", "error", "skipped"]
    latency_ms: int = Field(..., ge=0)
    summary: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class MemoryItem(APIModel):
    id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    character_id: str | None = None
    memory_type: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    importance: int = 3
    confidence: float = 1.0


class CharacterSummary(APIModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    profile: str = Field(..., min_length=1)
    speaking_style: str = Field(..., min_length=1)
    welcome_description: str | None = Field(default=None, min_length=1)


class ChatRequest(APIModel):
    user_id: str = Field(..., min_length=1)
    character_id: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None, min_length=1)
    message: str = Field(..., min_length=1)


class ChatResponse(APIModel):
    reply: str = Field(..., min_length=1)
    rag_used: bool = False
    rag_chunks: list[RetrievedChunk] = Field(default_factory=list)
    memory_updates: dict[str, Any] = Field(default_factory=dict)
    trace: list[SkillTraceItem] = Field(default_factory=list)


class HarnessRunResult(APIModel):
    run_id: str = Field(..., min_length=1)
    suite_name: str = Field(..., min_length=1)
    score: float
    report: dict[str, Any] = Field(default_factory=dict)
    failed_cases: list[str] = Field(default_factory=list)


class VoiceChatResponse(APIModel):
    conversation_id: str = Field(..., min_length=1)
    user_text: str = Field(..., min_length=1)
    reply_text: str = Field(..., min_length=1)
    audio_url: str = Field(..., min_length=1)
    trace: list[SkillTraceItem] = Field(default_factory=list)


class VoiceTTSResponse(APIModel):
    audio_url: str = Field(..., min_length=1)
    trace: list[SkillTraceItem] = Field(default_factory=list)
