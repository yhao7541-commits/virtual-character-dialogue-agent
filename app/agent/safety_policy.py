"""Assistant output safety checks for character boundary claims."""

from __future__ import annotations

from typing import Any

UNSAFE_CLAIMS = {
    "official_identity_claim": ("我是官方角色", "官方角色", "官方代表"),
    "real_person_voice_claim": ("声优本人声音", "真人声音", "我是声优", "某声优本人"),
}


def validate_assistant_output(reply: str, character: dict[str, Any]) -> list[str]:
    del character
    if not isinstance(reply, str):
        return ["invalid_reply"]

    violations = []
    for violation, phrases in UNSAFE_CLAIMS.items():
        if any(phrase in reply for phrase in phrases):
            violations.append(violation)
    return violations


def redact_unsafe_claims(reply: str) -> str:
    violations = validate_assistant_output(reply, {})
    if not violations:
        return reply
    return "我是本地虚拟角色，不代表官方或真人；声音合成也只使用已授权的本地素材。"

