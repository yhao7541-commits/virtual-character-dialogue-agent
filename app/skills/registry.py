"""Registry for agent skills."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from app.skills.base import Skill


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        if not isinstance(skill, Skill):
            raise TypeError("Expected Skill instance")

        skill_name = _normalize_skill_name(skill.name)
        if skill_name in self._skills:
            raise ValueError(f"Skill already registered: {skill_name}")

        self._skills[skill_name] = skill

    def get(self, name: str) -> Skill:
        normalized_name = _normalize_skill_name(name)
        try:
            return self._skills[normalized_name]
        except KeyError as exc:
            raise ValueError(f"Skill not registered: {normalized_name}") from exc

    async def call(self, name: str, input_data: dict[str, Any]) -> dict[str, Any]:
        started_at = perf_counter()
        skill_name = _safe_skill_name(name)

        try:
            skill = self.get(name)
            skill_name = _normalize_skill_name(skill.name)
            if not isinstance(input_data, dict):
                raise TypeError("Skill input_data must be a dict")

            result = await skill.run(skill.validate_input(input_data))
            if not isinstance(result, dict):
                raise TypeError(f"Skill {skill_name} must return a dict")

            return {
                "output": result,
                "trace": _build_trace(
                    skill_name=skill_name,
                    status="ok",
                    started_at=started_at,
                    summary={"output_keys": sorted(result.keys())},
                ),
            }
        except Exception as exc:
            return {
                "output": {},
                "trace": _build_trace(
                    skill_name=skill_name,
                    status="error",
                    started_at=started_at,
                    error=_brief_error(exc),
                ),
            }

    def list_skills(self) -> list[dict[str, str]]:
        return [
            {"name": skill_name, "description": skill.description}
            for skill_name, skill in self._skills.items()
        ]


def build_default_registry(dependencies: dict[str, Any]) -> SkillRegistry:
    from app.skills.character_skills import CharacterGetProfileSkill
    from app.skills.memory_skills import MemorySearchSkill, MemoryWriteSkill
    from app.skills.safety_skills import SafetyCheckSkill
    from app.skills.voice_skills import VoiceASRSkill, VoiceCloneSkill, VoiceTTSSkill

    registry = SkillRegistry()
    registry.register(
        CharacterGetProfileSkill(character_manager=dependencies.get("character_manager"))
    )
    registry.register(SafetyCheckSkill())
    registry.register(MemorySearchSkill())
    registry.register(MemoryWriteSkill(llm_client=dependencies.get("memory_llm_client")))
    if dependencies.get("asr_client") is not None:
        registry.register(VoiceASRSkill(dependencies["asr_client"]))
    if dependencies.get("tts_client") is not None:
        registry.register(VoiceTTSSkill(dependencies["tts_client"]))
    if dependencies.get("voice_clone_client") is not None:
        registry.register(VoiceCloneSkill(dependencies["voice_clone_client"]))
    return registry


def _normalize_skill_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Skill name must be a non-empty string")
    return name.strip().lower()


def _safe_skill_name(name: str) -> str:
    try:
        return _normalize_skill_name(name)
    except ValueError:
        return "<invalid>"


def _build_trace(
    *,
    skill_name: str,
    status: str,
    started_at: float,
    summary: dict[str, Any] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    trace = {
        "skill": skill_name,
        "status": status,
        "latency_ms": max(0, int((perf_counter() - started_at) * 1000)),
        "summary": summary or {},
    }
    if error is not None:
        trace["error"] = error
    return trace


def _brief_error(exc: Exception) -> str:
    message = " ".join(str(exc).strip().split())
    if not message:
        return exc.__class__.__name__
    return f"{exc.__class__.__name__}: {message[:240]}"
