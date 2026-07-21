import type { SupportPreference } from "../types";
import { clearAllProductChatOutboxes } from "./productChatOutbox";

export type PendingTurn = {
  accountId: string;
  conversationId: string;
  requestId: string;
  message: string;
  supportMode?: SupportPreference;
  followUpMemoryId?: string;
  createdAt: string;
};

export type FollowUpShowCandidate = {
  accountId: string;
  conversationId: string;
  memoryId: string;
};

const INDEX_KEY = "companion.pending_turn.scopes";
const SCOPE_PREFIX = "companion.pending_turn.";
const SHOW_CANDIDATE_PREFIX = "companion.follow_up_show.";
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const SUPPORT_MODES = new Set<SupportPreference>([
  "listen",
  "comfort",
  "problem_solve"
]);

function scopeKey(accountId: string, conversationId: string): string {
  return `${SCOPE_PREFIX}${encodeURIComponent(accountId)}.${encodeURIComponent(conversationId)}`;
}

function showCandidateKey(accountId: string, conversationId: string): string {
  return `${SHOW_CANDIDATE_PREFIX}${encodeURIComponent(accountId)}.${encodeURIComponent(conversationId)}`;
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
  pending: Omit<PendingTurn, "accountId" | "conversationId">
): PendingTurn {
  const key = scopeKey(accountId, conversationId);
  const stored: PendingTurn = {
    ...pending,
    accountId,
    conversationId,
    message: pending.message.trim()
  };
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
    const value = JSON.parse(serialized) as unknown;
    if (!isValidPendingTurn(value, accountId, conversationId)) {
      throw new Error("invalid pending turn");
    }
    return value;
  } catch {
    clearPendingScope(accountId, conversationId);
    return null;
  }
}

function isValidPendingTurn(
  value: unknown,
  accountId: string,
  conversationId: string
): value is PendingTurn {
  if (!value || typeof value !== "object") return false;
  const pending = value as Partial<PendingTurn>;
  if (
    pending.accountId !== accountId ||
    pending.conversationId !== conversationId ||
    typeof pending.requestId !== "string" ||
    !UUID_PATTERN.test(pending.requestId) ||
    typeof pending.message !== "string" ||
    typeof pending.createdAt !== "string" ||
    Number.isNaN(Date.parse(pending.createdAt))
  ) {
    return false;
  }
  const message = pending.message.trim();
  if (!message || message.length > 4000 || message !== pending.message) {
    return false;
  }
  if (
    pending.supportMode !== undefined &&
    !SUPPORT_MODES.has(pending.supportMode)
  ) {
    return false;
  }
  return (
    pending.followUpMemoryId === undefined ||
    (typeof pending.followUpMemoryId === "string" &&
      UUID_PATTERN.test(pending.followUpMemoryId))
  );
}

export function clearPendingScope(
  accountId: string,
  conversationId: string
): void {
  clearStoredKey(scopeKey(accountId, conversationId));
}

export function saveFollowUpShowCandidate(
  accountId: string,
  conversationId: string,
  memoryId: string
): FollowUpShowCandidate {
  if (!UUID_PATTERN.test(memoryId)) {
    throw new Error("invalid follow-up show candidate");
  }
  const key = showCandidateKey(accountId, conversationId);
  const candidate = { accountId, conversationId, memoryId };
  sessionStorage.setItem(key, JSON.stringify(candidate));
  const scopes = new Set(readIndex());
  scopes.add(key);
  sessionStorage.setItem(INDEX_KEY, JSON.stringify([...scopes]));
  return candidate;
}

export function loadFollowUpShowCandidate(
  accountId: string,
  conversationId: string
): FollowUpShowCandidate | null {
  const key = showCandidateKey(accountId, conversationId);
  const serialized = sessionStorage.getItem(key);
  if (!serialized) return null;
  try {
    const candidate = JSON.parse(serialized) as Partial<FollowUpShowCandidate>;
    if (
      candidate.accountId !== accountId ||
      candidate.conversationId !== conversationId ||
      typeof candidate.memoryId !== "string" ||
      !UUID_PATTERN.test(candidate.memoryId)
    ) {
      throw new Error("invalid follow-up show candidate");
    }
    return candidate as FollowUpShowCandidate;
  } catch {
    clearStoredKey(key);
    return null;
  }
}

export function clearFollowUpShowCandidate(
  accountId: string,
  conversationId: string
): void {
  clearStoredKey(showCandidateKey(accountId, conversationId));
}

function clearStoredKey(key: string): void {
  sessionStorage.removeItem(key);
  const scopes = readIndex().filter((item) => item !== key);
  if (scopes.length) {
    sessionStorage.setItem(INDEX_KEY, JSON.stringify(scopes));
  } else {
    sessionStorage.removeItem(INDEX_KEY);
  }
}

export function clearAllProductChatState(): void {
  clearAllProductChatOutboxes();
  readIndex().forEach((key) => sessionStorage.removeItem(key));
  sessionStorage.removeItem(INDEX_KEY);
}
