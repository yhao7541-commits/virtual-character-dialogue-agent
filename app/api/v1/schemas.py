from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.companion.names import normalize_companion_name
from app.db.models import CompanionMemory, Conversation, MemoryProposal, Message, User


SupportPreference = Literal["listen", "comfort", "problem_solve"]
SupportModeSource = Literal[
    "request_override",
    "explicit_text",
    "inferred",
    "preference_fallback",
    "error_fallback",
]


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(APIModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    adult_confirmed: StrictBool
    terms_version: str = Field(min_length=1, max_length=64)
    privacy_version: str = Field(min_length=1, max_length=64)
    invite_code: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if (
            value.count("@") != 1
            or any(character.isspace() for character in value)
        ):
            raise ValueError("Invalid email address")
        local_part, domain = value.split("@", 1)
        if not local_part or not domain:
            raise ValueError("Invalid email address")
        return value

    @field_validator("terms_version", "privacy_version", mode="before")
    @classmethod
    def normalize_policy_version(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginRequest(APIModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class OnboardingRequest(APIModel):
    companion_name: str
    support_preference: SupportPreference
    ai_disclosure_acknowledged: StrictBool

    @field_validator("companion_name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return normalize_companion_name(value) if isinstance(value, str) else value


class CompanionProfileRequest(APIModel):
    companion_name: str

    @field_validator("companion_name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return normalize_companion_name(value) if isinstance(value, str) else value


class PreferenceRequest(APIModel):
    support_preference: SupportPreference


class DeleteAccountRequest(APIModel):
    current_password: str | None = Field(default=None, max_length=128)


class UserResponse(APIModel):
    id: str
    email: str
    companion_name: str | None
    support_preference: SupportPreference | None
    onboarding_complete: bool

    @classmethod
    def from_user(cls, user: User) -> UserResponse:
        return cls(
            id=user.id,
            email=user.email_normalized,
            companion_name=user.companion_name,
            support_preference=user.support_preference,
            onboarding_complete=(
                user.support_preference is not None
                and user.ai_disclosure_acknowledged_at is not None
                and _is_valid_companion_name(user.companion_name)
            ),
        )


class AuthResponse(APIModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse


class CreateConversationRequest(APIModel):
    companion_id: str = Field(min_length=1, max_length=128)

    @field_validator("companion_id", mode="before")
    @classmethod
    def normalize_companion_id(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ConversationResponse(APIModel):
    id: str
    companion_id: str
    status: Literal["active", "archived"]
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_conversation(cls, conversation: Conversation) -> ConversationResponse:
        return cls(
            id=conversation.id,
            companion_id=conversation.companion_id,
            status=conversation.status,
            last_message_at=conversation.last_message_at,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )


class MessageResponse(APIModel):
    id: str
    conversation_id: str
    role: str
    content: str
    support_mode: str | None
    risk_level: str | None
    response_source: str | None
    created_at: datetime

    @classmethod
    def from_message(cls, message: Message) -> MessageResponse:
        return cls(
            id=message.id,
            conversation_id=message.conversation_id,
            role=message.role,
            content=message.content,
            support_mode=message.support_mode,
            risk_level=message.risk_level,
            response_source=message.response_source,
            created_at=message.created_at,
        )


class MessagePageResponse(APIModel):
    items: list[MessageResponse]
    next_cursor: str | None


class CompanionChatRequest(APIModel):
    conversation_id: UUID
    request_id: UUID
    message: str = Field(min_length=1, max_length=4000)
    support_mode: SupportPreference | None = None
    follow_up_memory_id: UUID | None = None

    @field_validator("message", mode="before")
    @classmethod
    def normalize_message(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class MemoryProposalPatchRequest(APIModel):
    content: str | None = None
    follow_up_at: str | None = None


class MemoryPatchRequest(APIModel):
    content: str | None = None
    follow_up_at: str | None = None


class MemoryProposalResponse(APIModel):
    id: str
    companion_id: str
    kind: str
    content: str
    reason_code: str
    follow_up_at: datetime | None
    status: str
    created_at: datetime
    resolved_at: datetime | None

    @classmethod
    def from_proposal(cls, proposal: MemoryProposal) -> MemoryProposalResponse:
        return cls(
            id=proposal.id,
            companion_id=proposal.companion_id,
            kind=proposal.kind,
            content=proposal.content,
            reason_code=proposal.reason_code,
            follow_up_at=proposal.follow_up_at,
            status=proposal.status,
            created_at=proposal.created_at,
            resolved_at=proposal.resolved_at,
        )


class CompanionChatResponse(APIModel):
    request_id: str
    conversation_id: str
    support_mode: Literal["listen", "comfort", "problem_solve", "neutral"]
    support_mode_source: SupportModeSource
    user_message: MessageResponse
    assistant_message: MessageResponse
    memory_proposals: list[MemoryProposalResponse]


class ChatReconciliationNotFound(APIModel):
    status: Literal["not_found"] = "not_found"


class ChatReconciliationInProgress(APIModel):
    status: Literal["in_progress"] = "in_progress"
    retry_after_seconds: int = Field(ge=1)


class ChatReconciliationFailed(APIModel):
    status: Literal["failed"] = "failed"
    failure_code: str


class ChatReconciliationSucceeded(APIModel):
    status: Literal["succeeded"] = "succeeded"
    result: CompanionChatResponse


ChatReconciliationResponse = Annotated[
    ChatReconciliationNotFound
    | ChatReconciliationInProgress
    | ChatReconciliationFailed
    | ChatReconciliationSucceeded,
    Field(discriminator="status"),
]


class MemoryResponse(APIModel):
    id: str
    companion_id: str
    kind: str
    content: str
    follow_up_at: datetime | None
    follow_up_status: str
    follow_up_shown_at: datetime | None
    follow_up_resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_memory(cls, memory: CompanionMemory) -> MemoryResponse:
        return cls(
            id=memory.id,
            companion_id=memory.companion_id,
            kind=memory.kind,
            content=memory.content,
            follow_up_at=memory.follow_up_at,
            follow_up_status=memory.follow_up_status,
            follow_up_shown_at=memory.follow_up_shown_at,
            follow_up_resolved_at=memory.follow_up_resolved_at,
            created_at=memory.created_at,
            updated_at=memory.updated_at,
        )


class MemoryProposalPageResponse(APIModel):
    items: list[MemoryProposalResponse]
    next_cursor: str | None


class MemoryPageResponse(APIModel):
    items: list[MemoryResponse]
    next_cursor: str | None


def _is_valid_companion_name(value: str | None) -> bool:
    if value is None:
        return False
    try:
        normalize_companion_name(value)
    except ValueError:
        return False
    return True
