from dataclasses import replace

import pytest


def test_get_settings_reads_env_file_and_parses_booleans(tmp_path) -> None:
    from app.core.config import get_settings

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=local",
                "DATABASE_URL=sqlite:///data/app.db",
                "LLM_PROVIDER=mock",
                "LLM_API_KEY=secret",
                "LLM_BASE_URL=http://localhost:11434",
                "LLM_MODEL=local-model",
                "LLM_ENABLE_THINKING=false",
                "MEMORY_LLM_MODEL=strong-memory-model",
                "MEMORY_LLM_ENABLE_THINKING=true",
                "EMBEDDING_PROVIDER=openai-compatible",
                "EMBEDDING_MODEL=text-embedding-v3",
                "DASHSCOPE_API_KEY=dashscope-secret",
                "RAG_PROVIDER=existing",
                "RAG_ENDPOINT=http://localhost:9000/search",
                "RAG_MCP_COMMAND=python",
                "RAG_MCP_ARGS=-m src.mcp_server.server",
                "RAG_MCP_CWD=D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
                "RAG_COLLECTION=knowledge_hub",
                "VOICE_ENABLED=true",
                "ASR_PROVIDER=dashscope",
                "ASR_MODEL=qwen3-asr-flash",
                "TTS_PROVIDER=dashscope",
                "TTS_MODEL=qwen3-tts-flash",
                "TTS_VOICE=Cherry",
                "TTS_CLONE_MODEL=qwen3-tts-vc-2026-01-22",
                "VOICE_CLONE_PROVIDER=dashscope",
                "MEMORY_ENABLED=false",
                "REGISTRATION_ENABLED=false",
                "SINGLE_CHARACTER_ID=character_001",
                "HARNESS_OUTPUT_DIR=harness/reports",
                "TRUSTED_ORIGINS=https://chat.example.com",
                "BACKGROUND_JOBS_ENABLED=true",
                "BACKGROUND_JOB_MAX_ATTEMPTS=4",
                "BACKGROUND_JOB_POLL_INTERVAL_MS=100",
                "BACKGROUND_JOB_RETENTION_HOURS=72",
            ]
        ),
        encoding="utf-8",
    )

    settings = get_settings(env_file, environ={})

    assert settings.app_env == "local"
    assert settings.database_url == "sqlite:///data/app.db"
    assert settings.llm_provider == "mock"
    assert settings.llm_api_key == "secret"
    assert settings.llm_base_url == "http://localhost:11434"
    assert settings.llm_model == "local-model"
    assert settings.llm_enable_thinking is False
    assert settings.memory_llm_model == "strong-memory-model"
    assert settings.memory_llm_enable_thinking is True
    assert settings.embedding_provider == "openai-compatible"
    assert settings.embedding_api_key == ""
    assert settings.embedding_base_url == ""
    assert settings.embedding_model == "text-embedding-v3"
    assert settings.dashscope_api_key == "dashscope-secret"
    assert settings.rag_provider == "existing"
    assert settings.rag_endpoint == "http://localhost:9000/search"
    assert settings.rag_mcp_command == "python"
    assert settings.rag_mcp_args == "-m src.mcp_server.server"
    assert settings.rag_mcp_cwd == "D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER"
    assert settings.rag_collection == "knowledge_hub"
    assert settings.voice_enabled is True
    assert settings.asr_provider == "dashscope"
    assert settings.asr_model == "qwen3-asr-flash"
    assert settings.tts_provider == "dashscope"
    assert settings.tts_model == "qwen3-tts-flash"
    assert settings.tts_voice == "Cherry"
    assert settings.tts_clone_model == "qwen3-tts-vc-2026-01-22"
    assert settings.voice_clone_provider == "dashscope"
    assert settings.memory_enabled is False
    assert settings.registration_enabled is False
    assert settings.single_character_id == "character_001"
    assert settings.harness_output_dir == "harness/reports"
    assert settings.trusted_origins == "https://chat.example.com"
    assert settings.background_jobs_enabled is True
    assert settings.background_job_max_attempts == 4
    assert settings.background_job_poll_interval_ms == 100
    assert settings.background_job_retention_hours == 72


def test_environment_values_override_env_file(tmp_path) -> None:
    from app.core.config import get_settings

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "DATABASE_URL=sqlite:///file.db",
                "LLM_PROVIDER=mock",
                "RAG_PROVIDER=existing",
                "HARNESS_OUTPUT_DIR=harness/reports",
            ]
        ),
        encoding="utf-8",
    )

    settings = get_settings(env_file, environ={"LLM_PROVIDER": "openai"})

    assert settings.llm_provider == "openai"


def test_validate_settings_reports_missing_field_name() -> None:
    from app.core.config import Settings, validate_settings

    settings = replace(Settings(), database_url="")

    with pytest.raises(ValueError, match="database_url"):
        validate_settings(settings)
