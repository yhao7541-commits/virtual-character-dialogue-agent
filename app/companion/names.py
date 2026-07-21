from __future__ import annotations

import unicodedata


def normalize_companion_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()

    if not normalized:
        raise ValueError("请输入角色名字")
    if len(normalized) > 20:
        raise ValueError("角色名字不能超过 20 个字符")
    if any(unicodedata.category(char) in {"Cc", "Cf"} for char in normalized):
        raise ValueError("角色名字不能包含控制或不可见字符")

    return normalized
