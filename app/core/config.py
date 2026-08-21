"""Local configuration loading for the application."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    database_url: str = "sqlite:///data/app.db"
    llm_provider: str = "mock"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_enable_thinking: bool | None = None
    memory_llm_model: str = ""
    memory_llm_enable_thinking: bool | None = None
    embedding_provider: str = "local"
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_model: str = "text-embedding-v3"
    dashscope_api_key: str = ""
    rag_provider: str = "existing"
    rag_endpoint: str = ""
    rag_mcp_command: str = "python"
    rag_mcp_args: str = "-m src.mcp_server.server"
    rag_mcp_cwd: str = ""
    rag_collection: str = "knowledge_hub"
    voice_enabled: bool = False
    asr_provider: str = "mock"
    asr_model: str = "qwen3-asr-flash"
    asr_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    tts_provider: str = "mock"
    tts_model: str = "qwen3-tts-flash"
    tts_voice: str = "Cherry"
    tts_base_url: str = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    tts_language_type: str = "Chinese"
    tts_clone_model: str = "qwen3-tts-vc-2026-01-22"
    voice_clone_provider: str = "local"
    voice_clone_base_url: str = "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/customization"
    memory_enabled: bool = True
    harness_output_dir: str = "harness/reports"
    session_cookie_name: str = "character_session"
    session_ttl_hours: int = 168
    registration_enabled: bool = False
    single_character_id: str = ""
    legacy_api_enabled: bool = True
    web_dist_dir: str = "web/dist"
    auth_attempt_limit: int = 8
    auth_attempt_window_seconds: int = 900
    trusted_origins: str = ""
    background_jobs_enabled: bool = True
    background_job_max_attempts: int = 3
    background_job_poll_interval_ms: int = 250
    background_job_retention_hours: int = 168


_ENV_TO_FIELD = {
    "APP_ENV": "app_env",
    "DATABASE_URL": "database_url",
    "LLM_PROVIDER": "llm_provider",
    "LLM_API_KEY": "llm_api_key",
    "LLM_BASE_URL": "llm_base_url",
    "LLM_MODEL": "llm_model",
    "LLM_ENABLE_THINKING": "llm_enable_thinking",
    "MEMORY_LLM_MODEL": "memory_llm_model",
    "MEMORY_LLM_ENABLE_THINKING": "memory_llm_enable_thinking",
    "EMBEDDING_PROVIDER": "embedding_provider",
    "EMBEDDING_API_KEY": "embedding_api_key",
    "EMBEDDING_BASE_URL": "embedding_base_url",
    "EMBEDDING_MODEL": "embedding_model",
    "DASHSCOPE_API_KEY": "dashscope_api_key",
    "RAG_PROVIDER": "rag_provider",
    "RAG_ENDPOINT": "rag_endpoint",
    "RAG_MCP_COMMAND": "rag_mcp_command",
    "RAG_MCP_ARGS": "rag_mcp_args",
    "RAG_MCP_CWD": "rag_mcp_cwd",
    "RAG_COLLECTION": "rag_collection",
    "VOICE_ENABLED": "voice_enabled",
    "ASR_PROVIDER": "asr_provider",
    "ASR_MODEL": "asr_model",
    "ASR_BASE_URL": "asr_base_url",
    "TTS_PROVIDER": "tts_provider",
    "TTS_MODEL": "tts_model",
    "TTS_VOICE": "tts_voice",
    "TTS_BASE_URL": "tts_base_url",
    "TTS_LANGUAGE_TYPE": "tts_language_type",
    "TTS_CLONE_MODEL": "tts_clone_model",
    "VOICE_CLONE_PROVIDER": "voice_clone_provider",
    "VOICE_CLONE_BASE_URL": "voice_clone_base_url",
    "MEMORY_ENABLED": "memory_enabled",
    "HARNESS_OUTPUT_DIR": "harness_output_dir",
    "SESSION_COOKIE_NAME": "session_cookie_name",
    "SESSION_TTL_HOURS": "session_ttl_hours",
    "REGISTRATION_ENABLED": "registration_enabled",
    "SINGLE_CHARACTER_ID": "single_character_id",
    "LEGACY_API_ENABLED": "legacy_api_enabled",
    "WEB_DIST_DIR": "web_dist_dir",
    "AUTH_ATTEMPT_LIMIT": "auth_attempt_limit",
    "AUTH_ATTEMPT_WINDOW_SECONDS": "auth_attempt_window_seconds",
    "TRUSTED_ORIGINS": "trusted_origins",
    "BACKGROUND_JOBS_ENABLED": "background_jobs_enabled",
    "BACKGROUND_JOB_MAX_ATTEMPTS": "background_job_max_attempts",
    "BACKGROUND_JOB_POLL_INTERVAL_MS": "background_job_poll_interval_ms",
    "BACKGROUND_JOB_RETENTION_HOURS": "background_job_retention_hours",
}

_BOOL_FIELDS = {
    "voice_enabled",
    "memory_enabled",
    "registration_enabled",
    "llm_enable_thinking",
    "memory_llm_enable_thinking",
    "legacy_api_enabled",
    "background_jobs_enabled",
}
_INT_FIELDS = {
    "session_ttl_hours",
    "auth_attempt_limit",
    "auth_attempt_window_seconds",
    "background_job_max_attempts",
    "background_job_poll_interval_ms",
    "background_job_retention_hours",
}
_REQUIRED_FIELDS = ("database_url", "llm_provider", "rag_provider", "harness_output_dir")


def get_settings(
    env_path: str | Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    values = _read_env_file(Path(env_path) if env_path is not None else Path(".env"))
    source = os.environ if environ is None else environ

    for env_name in _ENV_TO_FIELD:
        if env_name in source:
            values[env_name] = source[env_name]

    field_values = {}
    for env_name, field_name in _ENV_TO_FIELD.items():
        if env_name not in values:
            continue

        value = values[env_name]
        if field_name in _BOOL_FIELDS:
            field_values[field_name] = _parse_bool(value, env_name)
        elif field_name in _INT_FIELDS:
            field_values[field_name] = _parse_positive_int(value, env_name)
        else:
            field_values[field_name] = value

    settings = Settings(**field_values)
    validate_settings(settings)
    return settings


def validate_settings(settings: Settings) -> None:
    missing = [
        field_name
        for field_name in _REQUIRED_FIELDS
        if not str(getattr(settings, field_name)).strip()
    ]
    if missing:
        raise ValueError(f"Missing required settings: {', '.join(missing)}")


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _parse_bool(value: str, field_name: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{field_name} must be a boolean value")


def _parse_positive_int(value: str, field_name: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a positive integer") from exc
    if parsed <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return parsed
