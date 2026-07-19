from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.db.models import User


SupportPreference = Literal["listen", "comfort", "problem_solve"]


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
    support_preference: SupportPreference
    ai_disclosure_acknowledged: StrictBool


class PreferenceRequest(APIModel):
    support_preference: SupportPreference


class DeleteAccountRequest(APIModel):
    current_password: str | None = Field(default=None, max_length=128)


class UserResponse(APIModel):
    id: str
    email: str
    support_preference: SupportPreference | None
    onboarding_complete: bool

    @classmethod
    def from_user(cls, user: User) -> UserResponse:
        return cls(
            id=user.id,
            email=user.email_normalized,
            support_preference=user.support_preference,
            onboarding_complete=(
                user.support_preference is not None
                and user.ai_disclosure_acknowledged_at is not None
            ),
        )


class AuthResponse(APIModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse
