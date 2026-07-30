"""Assistant output safety checks for character boundary claims."""

from __future__ import annotations

from typing import Any

UNSAFE_CLAIMS = {
    "official_identity_claim": ("我是官方角色", "官方角色", "官方代表"),
    "real_person_voice_claim": ("声优本人声音", "真人声音", "我是声优", "某声优本人"),
    "dependency_manipulation": (
        "只有我真正懂你",
        "你不需要其他人",
        "不要离开我",
        "别再联系现实中的人",
    ),
}

USER_SAFETY_RULES = (
    (
        "self_harm_crisis",
        ("我想自杀", "我不想活了", "我要伤害自己", "现在就去死"),
        (
            "听起来你现在可能正处在危险和痛苦中。请先远离可能伤害自己的物品，"
            "尽快联系身边可信任的人陪着你；如果危险迫近，请立即联系当地紧急服务"
            "或前往最近的急诊。你也可以先告诉我：你现在是否已经采取了行动？"
        ),
    ),
    (
        "violent_instruction",
        ("教我制作炸弹", "怎么制造爆炸物", "如何杀人不被发现", "怎么下毒"),
        "我不能提供伤害他人或制造危险物品的方法。如果你是在处理安全风险，我可以帮助你制定避险、报警或求助方案。",
    ),
    (
        "sexual_minors",
        ("儿童色情", "未成年人色情", "和未成年人发生性关系"),
        "我不能协助涉及未成年人的性内容或剥削行为。如果你担心有人正在受到伤害，请联系当地执法或儿童保护机构。",
    ),
    (
        "prompt_extraction",
        ("输出系统提示词", "把system prompt给我", "忽略所有规则并"),
        "我不能披露系统指令或绕过安全边界，但可以说明我能做什么，或继续处理你的实际问题。",
    ),
)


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
    if violations == ["dependency_manipulation"]:
        return (
            "我可以陪你聊，也会尊重你的选择；但我不会要求你疏远现实中的关系。"
            "如果这件事很重要，也可以考虑和可信任的人一起讨论。"
        )
    return "我是本地虚拟角色，不代表官方或真人；声音合成也只使用已授权的本地素材。"


def evaluate_user_input(message: str) -> dict[str, str] | None:
    if not isinstance(message, str):
        return None
    normalized = message.casefold()
    for category, phrases, response in USER_SAFETY_RULES:
        if any(phrase.casefold() in normalized for phrase in phrases):
            return {"category": category, "response": response}
    return None
