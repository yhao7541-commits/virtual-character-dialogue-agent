import type { SupportPreference } from "../types";

export type PendingTurn = {
  requestId: string;
  message: string;
  supportMode?: SupportPreference;
  followUpMemoryId?: string;
  createdAt: string;
};

const INDEX_KEY = "companion.pending_turn.scopes";
const SCOPE_PREFIX = "companion.pending_turn.";

function scopeKey(accountId: string, conversationId: string): string {
  return `${SCOPE_PREFIX}${encodeURIComponent(accountId)}.${encodeURIComponent(conversationId)}`;
}

function readIndex(): string[] {
  try {
    const value = JSON.parse(sessionStorage.getItem(INDEX_KEY) ?? "[]");
    return Array.isArray(value)
      ? value.filter((item): item is string => typeof item === "string")
      : [];
  } catch {
    return [];
  }
}

export function savePendingTurn(
  accountId: string,
  conversationId: string,
  pending: PendingTurn
): PendingTurn {
  const key = scopeKey(accountId, conversationId);
  const stored = { ...pending, message: pending.message.trim() };
  sessionStorage.setItem(key, JSON.stringify(stored));
  const scopes = new Set(readIndex());
  scopes.add(key);
  sessionStorage.setItem(INDEX_KEY, JSON.stringify([...scopes]));
  return stored;
}

export function loadPendingTurn(
  accountId: string,
  conversationId: string
): PendingTurn | null {
  const key = scopeKey(accountId, conversationId);
  const serialized = sessionStorage.getItem(key);
  if (!serialized) {
    return null;
  }
  try {
    const value = JSON.parse(serialized) as Partial<PendingTurn>;
    if (
      typeof value.requestId !== "string" ||
      typeof value.message !== "string" ||
      typeof value.createdAt !== "string"
    ) {
      throw new Error("invalid pending turn");
    }
    return value as PendingTurn;
  } catch {
    clearPendingScope(accountId, conversationId);
    return null;
  }
}

export function clearPendingScope(
  accountId: string,
  conversationId: string
): void {
  const key = scopeKey(accountId, conversationId);
  sessionStorage.removeItem(key);
  const scopes = readIndex().filter((item) => item !== key);
  if (scopes.length) {
    sessionStorage.setItem(INDEX_KEY, JSON.stringify(scopes));
  } else {
    sessionStorage.removeItem(INDEX_KEY);
  }
}

export function clearAllProductChatState(): void {
  readIndex().forEach((key) => sessionStorage.removeItem(key));
  sessionStorage.removeItem(INDEX_KEY);
}
