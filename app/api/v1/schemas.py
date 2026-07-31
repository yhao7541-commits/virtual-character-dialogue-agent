"""Schemas for the authenticated consumer API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from app.api.schemas import APIModel, RetrievedChunk, SkillTraceItem


class AuthCredentials(APIModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=256)


class UserPublic(APIModel):
    id: str
    email: str
    created_at: str


class PasswordChange(APIModel):
    current_password: str = Field(..., min_length=8, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class AccountDelete(APIModel):
    password: str = Field(..., min_length=8, max_length=256)


class CharacterCreate(APIModel):
    name: str = Field(..., min_length=1, max_length=80)
    profile: str = Field(..., min_length=1, max_length=4000)
    personality: str = Field(..., min_length=1, max_length=4000)
    speaking_style: str = Field(..., min_length=1, max_length=4000)
    boundaries: str = Field(..., min_length=1, max_length=4000)
    welcome_description: str | None = Field(default=None, min_length=1, max_length=4000)


class CharacterUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    profile: str | None = Field(default=None, min_length=1, max_length=4000)
    personality: str | None = Field(default=None, min_length=1, max_length=4000)
    speaking_style: str | None = Field(default=None, min_length=1, max_length=4000)
    boundaries: str | None = Field(default=None, min_length=1, max_length=4000)
    welcome_description: str | None = Field(default=None, min_length=1, max_length=4000)


class CharacterPublic(APIModel):
    id: str
    name: str
    profile: str
    personality: str
    speaking_style: str
    boundaries: str
    welcome_description: str | None = None
    is_builtin: bool
    is_editable: bool


class ConsumerChatRequest(APIModel):
    character_id: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None, min_length=1)
    message: str = Field(..., min_length=1, max_length=12000)


class ConsumerChatResponse(APIModel):
    conversation_id: str
    reply: str
    rag_used: bool = False
    rag_chunks: list[RetrievedChunk] = Field(default_factory=list)
    memory_updates: dict[str, Any] = Field(default_factory=dict)
    trace: list[SkillTraceItem] = Field(default_factory=list)


class ConversationSummary(APIModel):
    id: str
    character_id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int


class ConversationMessage(APIModel):
    id: str
    role: str
    content: str
    created_at: str


class ConversationDetail(ConversationSummary):
    user_id: str
    messages: list[ConversationMessage]


class MemoryTopicUpdate(APIModel):
    description: str = Field(..., min_length=1, max_length=4000)
    content: str = Field(..., min_length=1, max_length=12000)


class VoiceTTSJobCreate(APIModel):
    text: str = Field(..., min_length=1, max_length=12000)
    voice_id: str | None = Field(default=None, min_length=1, max_length=200)


class VoiceTTSJobPublic(APIModel):
    job_id: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    audio_url: str | None = None
    error: str | None = None
    trace: list[SkillTraceItem] = Field(default_factory=list)


class ConsumerVoiceChatResponse(APIModel):
    conversation_id: str
    user_text: str
    reply_text: str
    trace: list[SkillTraceItem] = Field(default_factory=list)


class VoiceProfilePublic(APIModel):
    id: str
    display_name: str
    sample_count: int
    ai_synthesis_label: str
    created_at: str
