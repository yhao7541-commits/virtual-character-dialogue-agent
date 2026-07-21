const CONTROL_OR_FORMAT_CHARACTER = /[\p{Cc}\p{Cf}]/u;

export function normalizeCompanionName(value: string): string {
  return value.normalize("NFKC").trim();
}

export function validateCompanionName(value: string): string | null {
  const normalized = normalizeCompanionName(value);

  if (normalized.length === 0) {
    return "请输入角色名字";
  }
  if (Array.from(normalized).length > 20) {
    return "角色名字不能超过 20 个字符";
  }
  if (CONTROL_OR_FORMAT_CHARACTER.test(normalized)) {
    return "角色名字不能包含控制或不可见字符";
  }

  return null;
}
