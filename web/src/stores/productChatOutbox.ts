import type { SupportPreference } from "../types";
import {
  normalizeCompanionName,
  validateCompanionName
} from "../utils/companionName";

export type OutboxTurnStatus = "queued" | "sending" | "unknown" | "failed";

export type OutboxTurn = {
  accountId: string;
  conversationId: string;
  requestId: string;
  message: string;
  supportMode?: SupportPreference;
  followUpMemoryId?: string;
  companionNameAtDispatch?: string;
  createdAt: string;
  status: OutboxTurnStatus;
};

export type RecoveryDraft = Pick<
  OutboxTurn,
  | "message"
  | "supportMode"
  | "followUpMemoryId"
  | "companionNameAtDispatch"
  | "createdAt"
> & {
  reason: "request_id_conflict" | "conversation_not_found";
};

export type ProductChatOutboxSnapshot = {
  turns: readonly OutboxTurn[];
  recoveryDrafts: readonly RecoveryDraft[];
};

type OutboxListener = () => void;
type DisposalListener = (
  scope: { accountId: string; conversationId: string } | null
) => void;

const INDEX_KEY = "companion.outbox.scopes";
const SCOPE_PREFIX = "companion.outbox.";
const MAX_TURNS = 20;
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const SUPPORT_MODES = new Set<SupportPreference>([
  "listen",
  "comfort",
  "problem_solve"
]);
const STATUSES = new Set<OutboxTurnStatus>([
  "queued",
  "sending",
  "unknown",
  "failed"
]);
const EMPTY_SNAPSHOT: ProductChatOutboxSnapshot = Object.freeze({
  turns: Object.freeze([]),
  recoveryDrafts: Object.freeze([])
});

const snapshots = new Map<string, ProductChatOutboxSnapshot>();
const listeners = new Map<string, Set<OutboxListener>>();
const disposalListeners = new Set<DisposalListener>();

function scopeKey(accountId: string, conversationId: string): string {
  return `${SCOPE_PREFIX}${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
}

function storedScopeKeys(): string[] {
  const keys: string[] = [];
  for (let index = 0; index < sessionStorage.length; index += 1) {
    const key = sessionStorage.key(index);
    if (key && isScopeStorageKey(key)) keys.push(key);
  }
  return keys;
}

function readIndex(): string[] {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(INDEX_KEY) ?? "[]");
    return Array.isArray(parsed)
      ? parsed.filter(
          (value): value is string =>
            typeof value === "string" && isScopeStorageKey(value)
        )
      : [];
  } catch {
    return [];
  }
}

function isScopeStorageKey(value: string): boolean {
  if (!value.startsWith(SCOPE_PREFIX) || value === INDEX_KEY) return false;
  const parts = value.slice(SCOPE_PREFIX.length).split("/");
  if (parts.length !== 2 || parts.some((part) => part.length === 0)) return false;
  try {
    return parts.every(
      (part) => encodeURIComponent(decodeURIComponent(part)) === part
    );
  } catch {
    return false;
  }
}

function freezeSnapshot(
  turns: readonly OutboxTurn[],
  recoveryDrafts: readonly RecoveryDraft[]
): ProductChatOutboxSnapshot {
  return Object.freeze({
    turns: Object.freeze(turns.map((turn) => Object.freeze({ ...turn }))),
    recoveryDrafts: Object.freeze(
      recoveryDrafts.map((draft) => Object.freeze({ ...draft }))
    )
  });
}

function emit(key: string): void {
  notifyListeners(listeners.get(key));
}

function notifyListeners<T>(
  scoped: Iterable<T> | undefined,
  notify: (listener: T) => unknown = (listener) =>
    (listener as () => unknown)()
): void {
  if (!scoped) return;
  for (const listener of scoped) {
    try {
      const result = notify(listener);
      if (
        result &&
        (typeof result === "object" || typeof result === "function") &&
        "then" in result
      ) {
        void Promise.resolve(result).catch(() => undefined);
      }
    } catch {
      // Subscribers cannot interrupt durable storage state changes.
    }
  }
}

function persist(
  accountId: string,
  conversationId: string,
  snapshot: ProductChatOutboxSnapshot
): ProductChatOutboxSnapshot {
  const key = scopeKey(accountId, conversationId);
  const previousScope = sessionStorage.getItem(key);
  const previousIndex = sessionStorage.getItem(INDEX_KEY);
  const next = freezeSnapshot(snapshot.turns, snapshot.recoveryDrafts);
  try {
    sessionStorage.setItem(key, JSON.stringify(next));
    const index = new Set(readIndex());
    index.add(key);
    sessionStorage.setItem(INDEX_KEY, JSON.stringify([...index]));
  } catch (error) {
    try {
      if (previousScope === null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, previousScope);
      if (previousIndex === null) sessionStorage.removeItem(INDEX_KEY);
      else sessionStorage.setItem(INDEX_KEY, previousIndex);
    } catch {
      // Best-effort rollback; the in-memory snapshot is never advanced.
    }
    throw new Error("Could not persist companion outbox", { cause: error });
  }
  snapshots.set(key, next);
  emit(key);
  return next;
}

function isIsoTimestamp(value: unknown): value is string {
  if (typeof value !== "string") return false;
  return (
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2})$/.test(
      value
    ) && !Number.isNaN(Date.parse(value))
  );
}

function isValidTurn(
  value: unknown,
  accountId: string,
  conversationId: string
): value is OutboxTurn {
  if (!value || typeof value !== "object") return false;
  const turn = value as Partial<OutboxTurn>;
  if (
    turn.accountId !== accountId ||
    turn.conversationId !== conversationId ||
    typeof turn.requestId !== "string" ||
    !UUID_PATTERN.test(turn.requestId) ||
    typeof turn.message !== "string" ||
    turn.message.trim() !== turn.message ||
    turn.message.length < 1 ||
    turn.message.length > 4000 ||
    !isIsoTimestamp(turn.createdAt) ||
    typeof turn.status !== "string" ||
    !STATUSES.has(turn.status as OutboxTurnStatus)
  ) {
    return false;
  }
  if (
    turn.supportMode !== undefined &&
    !SUPPORT_MODES.has(turn.supportMode)
  ) {
    return false;
  }
  if (
    turn.followUpMemoryId !== undefined &&
    (typeof turn.followUpMemoryId !== "string" ||
      !UUID_PATTERN.test(turn.followUpMemoryId))
  ) {
    return false;
  }
  return (
    turn.companionNameAtDispatch === undefined ||
    (typeof turn.companionNameAtDispatch === "string" &&
      normalizeCompanionName(turn.companionNameAtDispatch) ===
        turn.companionNameAtDispatch &&
      validateCompanionName(turn.companionNameAtDispatch) === null)
  );
}

function sanitizeRecoveryDraft(value: unknown): RecoveryDraft | null {
  if (!value || typeof value !== "object") return null;
  const draft = value as Partial<RecoveryDraft>;
  const syntheticTurn = {
    ...draft,
    accountId: "recovery",
    conversationId: "recovery",
    requestId: "11111111-1111-4111-8111-111111111111",
    status: "queued"
  };
  if (
    (draft.reason !== "request_id_conflict" &&
      draft.reason !== "conversation_not_found") ||
    !isValidTurn(syntheticTurn, "recovery", "recovery")
  ) {
    return null;
  }
  return {
    reason: draft.reason,
    message: draft.message!,
    createdAt: draft.createdAt!,
    ...(draft.supportMode ? { supportMode: draft.supportMode } : {}),
    ...(draft.followUpMemoryId
      ? { followUpMemoryId: draft.followUpMemoryId }
      : {}),
    ...(draft.companionNameAtDispatch
      ? { companionNameAtDispatch: draft.companionNameAtDispatch }
      : {})
  };
}

function deserializeSnapshot(
  serialized: string,
  accountId: string,
  conversationId: string
): ProductChatOutboxSnapshot {
  let raw: { turns?: unknown; recoveryDrafts?: unknown } = {};
  try {
    raw = JSON.parse(serialized) as typeof raw;
  } catch {
    // Invalid JSON is represented as an empty scope.
  }
  const turns = Array.isArray(raw.turns)
    ? raw.turns
        .filter((value) => isValidTurn(value, accountId, conversationId))
        .slice(0, MAX_TURNS)
        .map((turn) =>
          turn.status === "sending"
            ? { ...turn, status: "unknown" as const }
            : turn
        )
    : [];
  const recoveryDrafts = Array.isArray(raw.recoveryDrafts)
    ? raw.recoveryDrafts
        .map(sanitizeRecoveryDraft)
        .filter((draft): draft is RecoveryDraft => draft !== null)
        .slice(0, MAX_TURNS)
    : [];
  return freezeSnapshot(turns, recoveryDrafts);
}

export function loadProductChatOutbox(
  accountId: string,
  conversationId: string,
  forceReload = false
): ProductChatOutboxSnapshot {
  const key = scopeKey(accountId, conversationId);
  if (!forceReload) {
    const cached = snapshots.get(key);
    if (cached) return cached;
  }
  const serialized = sessionStorage.getItem(key);
  if (!serialized) {
    snapshots.set(key, EMPTY_SNAPSHOT);
    return EMPTY_SNAPSHOT;
  }

  return persist(
    accountId,
    conversationId,
    deserializeSnapshot(serialized, accountId, conversationId)
  );
}

export function getOutboxSnapshot(
  accountId: string,
  conversationId: string
): ProductChatOutboxSnapshot {
  return loadProductChatOutbox(accountId, conversationId);
}

export function subscribeProductChatOutbox(
  accountId: string,
  conversationId: string,
  listener: OutboxListener
): () => void {
  const key = scopeKey(accountId, conversationId);
  const scoped = listeners.get(key) ?? new Set<OutboxListener>();
  scoped.add(listener);
  listeners.set(key, scoped);
  return () => {
    scoped.delete(listener);
    if (scoped.size === 0) listeners.delete(key);
  };
}

export function enqueueOutboxTurn(
  accountId: string,
  conversationId: string,
  input: Omit<
    OutboxTurn,
    "accountId" | "conversationId" | "status" | "companionNameAtDispatch"
  >
): OutboxTurn {
  const current = getOutboxSnapshot(accountId, conversationId);
  if (current.recoveryDrafts.length > 0) {
    throw new Error("Recovery drafts must be acknowledged before enqueue");
  }
  if (current.turns.length >= MAX_TURNS) {
    throw new Error("Companion outbox cannot exceed 20 turns");
  }
  const turn: OutboxTurn = {
    ...input,
    accountId,
    conversationId,
    message: input.message.trim(),
    status: "queued"
  };
  if (!isValidTurn(turn, accountId, conversationId)) {
    throw new Error("Invalid companion outbox turn");
  }
  persist(accountId, conversationId, {
    ...current,
    turns: [...current.turns, turn]
  });
  return getOutboxSnapshot(accountId, conversationId).turns.at(-1)!;
}

export function updateOutboxHead(
  accountId: string,
  conversationId: string,
  requestId: string,
  patch: Partial<
    Pick<
      OutboxTurn,
      "status" | "companionNameAtDispatch" | "followUpMemoryId"
    >
  >
): OutboxTurn {
  const current = getOutboxSnapshot(accountId, conversationId);
  const head = current.turns[0];
  if (!head || head.requestId !== requestId) {
    throw new Error("Only the companion outbox head can be updated");
  }
  const updated: OutboxTurn = { ...head, ...patch };
  if ("followUpMemoryId" in patch && patch.followUpMemoryId === undefined) {
    delete updated.followUpMemoryId;
  }
  if (
    "companionNameAtDispatch" in patch &&
    patch.companionNameAtDispatch === undefined
  ) {
    delete updated.companionNameAtDispatch;
  }
  if (!isValidTurn(updated, accountId, conversationId)) {
    throw new Error("Invalid companion outbox update");
  }
  persist(accountId, conversationId, {
    ...current,
    turns: [updated, ...current.turns.slice(1)]
  });
  return getOutboxSnapshot(accountId, conversationId).turns[0];
}

export function removeOutboxHead(
  accountId: string,
  conversationId: string,
  requestId: string
): void {
  const current = getOutboxSnapshot(accountId, conversationId);
  if (current.turns[0]?.requestId !== requestId) {
    throw new Error("Only the companion outbox head can be removed");
  }
  persist(accountId, conversationId, {
    ...current,
    turns: current.turns.slice(1)
  });
}

export function abandonOutboxTurn(
  accountId: string,
  conversationId: string,
  requestId: string
): void {
  const current = getOutboxSnapshot(accountId, conversationId);
  const index = current.turns.findIndex((turn) => turn.requestId === requestId);
  const turn = current.turns[index];
  if (!turn || (turn.status !== "queued" && turn.status !== "failed")) {
    throw new Error("Cannot abandon a sending or unknown outbox turn");
  }
  persist(accountId, conversationId, {
    ...current,
    turns: current.turns.filter((candidate) => candidate !== turn)
  });
}

export function retryFailedOutboxTurn(
  accountId: string,
  conversationId: string,
  requestId: string,
  newRequestId: string
): OutboxTurn {
  const current = getOutboxSnapshot(accountId, conversationId);
  const index = current.turns.findIndex((turn) => turn.requestId === requestId);
  const failed = current.turns[index];
  if (!failed || failed.status !== "failed") {
    throw new Error("Only failed outbox turns can be retried");
  }
  if (
    newRequestId === requestId ||
    current.turns.some((turn) => turn.requestId === newRequestId)
  ) {
    throw new Error("A failed outbox retry requires a new request id");
  }
  const retried: OutboxTurn = {
    ...failed,
    requestId: newRequestId,
    status: "queued"
  };
  delete retried.companionNameAtDispatch;
  if (!isValidTurn(retried, accountId, conversationId)) {
    throw new Error("Invalid companion outbox retry");
  }
  const turns = [...current.turns];
  turns[index] = retried;
  persist(accountId, conversationId, { ...current, turns });
  return getOutboxSnapshot(accountId, conversationId).turns[index];
}

export function recoverUnsafeOutbox(
  accountId: string,
  conversationId: string,
  reason: RecoveryDraft["reason"]
): readonly RecoveryDraft[] {
  const current = getOutboxSnapshot(accountId, conversationId);
  const recoveryDrafts = [
    ...current.recoveryDrafts,
    ...current.turns.map(
      ({
        requestId: _requestId,
        accountId: _accountId,
        conversationId: _conversationId,
        status: _status,
        ...draft
      }) => ({ ...draft, reason })
    )
  ].slice(0, MAX_TURNS);
  persist(accountId, conversationId, { turns: [], recoveryDrafts });
  return getOutboxSnapshot(accountId, conversationId).recoveryDrafts;
}

export function acknowledgeRecoveryDraft(
  accountId: string,
  conversationId: string,
  index: number
): RecoveryDraft {
  const current = getOutboxSnapshot(accountId, conversationId);
  const draft = current.recoveryDrafts[index];
  if (!draft) throw new Error("Unknown recovery draft");
  persist(accountId, conversationId, {
    ...current,
    recoveryDrafts: current.recoveryDrafts.filter(
      (_candidate, candidateIndex) => candidateIndex !== index
    )
  });
  return draft;
}

export function requeueRecoveryDrafts(
  accountId: string,
  conversationId: string,
  requestIds: readonly string[]
): readonly OutboxTurn[] {
  const current = getOutboxSnapshot(accountId, conversationId);
  if (
    !current.recoveryDrafts.length ||
    requestIds.length !== current.recoveryDrafts.length
  ) {
    throw new Error("Recovery requeue requires one new id per draft");
  }
  if (
    current.turns.length + current.recoveryDrafts.length > MAX_TURNS ||
    new Set(requestIds).size !== requestIds.length ||
    requestIds.some((requestId) =>
      current.turns.some((turn) => turn.requestId === requestId)
    )
  ) {
    throw new Error("Recovery requeue requires available unique request ids");
  }

  const recovered = current.recoveryDrafts.map((draft, index): OutboxTurn => {
    const turn: OutboxTurn = {
      accountId,
      conversationId,
      requestId: requestIds[index],
      message: draft.message,
      createdAt: draft.createdAt,
      status: "queued",
      ...(draft.supportMode ? { supportMode: draft.supportMode } : {}),
      ...(draft.followUpMemoryId
        ? { followUpMemoryId: draft.followUpMemoryId }
        : {})
    };
    if (!isValidTurn(turn, accountId, conversationId)) {
      throw new Error("Invalid recovery requeue turn");
    }
    return turn;
  });

  persist(accountId, conversationId, {
    turns: [...current.turns, ...recovered],
    recoveryDrafts: []
  });
  return getOutboxSnapshot(accountId, conversationId).turns.slice(
    current.turns.length
  );
}

export function migrateRecoveryDraftsToScope(
  accountId: string,
  conversationId: string,
  nextConversationId: string,
  requestIds: readonly string[]
): readonly OutboxTurn[] {
  const sourceKey = scopeKey(accountId, conversationId);
  const targetKey = scopeKey(accountId, nextConversationId);
  const sourceStorage = sessionStorage.getItem(sourceKey);
  const targetStorage = sessionStorage.getItem(targetKey);
  const indexStorage = sessionStorage.getItem(INDEX_KEY);
  const sourceHadCache = snapshots.has(sourceKey);
  const targetHadCache = snapshots.has(targetKey);
  const sourceCached = snapshots.get(sourceKey);
  const targetCached = snapshots.get(targetKey);
  const current =
    sourceCached ??
    (sourceStorage === null
      ? EMPTY_SNAPSHOT
      : deserializeSnapshot(sourceStorage, accountId, conversationId));
  if (
    !current.recoveryDrafts.length ||
    requestIds.length !== current.recoveryDrafts.length
  ) {
    throw new Error("Recovery migration requires one new id per draft");
  }
  if (new Set(requestIds).size !== requestIds.length) {
    throw new Error("Recovery migration requires unique request ids");
  }
  const target =
    targetCached ??
    (targetStorage === null
      ? EMPTY_SNAPSHOT
      : deserializeSnapshot(targetStorage, accountId, nextConversationId));
  if (target.turns.length || target.recoveryDrafts.length) {
    throw new Error("Recovery migration target must be empty");
  }
  const turns = current.recoveryDrafts.map((draft, index): OutboxTurn => {
    const turn: OutboxTurn = {
      accountId,
      conversationId: nextConversationId,
      requestId: requestIds[index],
      message: draft.message,
      createdAt: draft.createdAt,
      status: "queued",
      ...(draft.supportMode ? { supportMode: draft.supportMode } : {}),
      ...(draft.followUpMemoryId
        ? { followUpMemoryId: draft.followUpMemoryId }
        : {})
    };
    if (!isValidTurn(turn, accountId, nextConversationId)) {
      throw new Error("Invalid recovery migration turn");
    }
    return turn;
  });
  const next = freezeSnapshot(turns, []);
  const index = new Set(readIndex());
  index.delete(sourceKey);
  index.add(targetKey);
  try {
    sessionStorage.setItem(targetKey, JSON.stringify(next));
    sessionStorage.removeItem(sourceKey);
    sessionStorage.setItem(INDEX_KEY, JSON.stringify([...index]));
  } catch (error) {
    let rollbackComplete = true;
    for (const [key, value] of [
      [targetKey, targetStorage],
      [sourceKey, sourceStorage],
      [INDEX_KEY, indexStorage]
    ] as const) {
      try {
        if (value === null) sessionStorage.removeItem(key);
        else sessionStorage.setItem(key, value);
      } catch {
        rollbackComplete = false;
      }
    }
    try {
      rollbackComplete =
        rollbackComplete &&
        sessionStorage.getItem(sourceKey) === sourceStorage &&
        sessionStorage.getItem(targetKey) === targetStorage &&
        sessionStorage.getItem(INDEX_KEY) === indexStorage;
    } catch {
      rollbackComplete = false;
    }
    if (rollbackComplete) {
      if (sourceHadCache) snapshots.set(sourceKey, sourceCached!);
      else snapshots.delete(sourceKey);
      if (targetHadCache) snapshots.set(targetKey, targetCached!);
      else snapshots.delete(targetKey);
    } else {
      snapshots.delete(sourceKey);
      snapshots.delete(targetKey);
    }
    throw new Error("Could not migrate companion outbox", { cause: error });
  }
  snapshots.set(targetKey, next);
  snapshots.delete(sourceKey);
  emit(targetKey);
  emit(sourceKey);
  notifyListeners(disposalListeners, (listener) =>
    listener({ accountId, conversationId })
  );
  return next.turns;
}

export function registerProductChatOutboxDisposal(
  listener: DisposalListener
): () => void {
  disposalListeners.add(listener);
  return () => disposalListeners.delete(listener);
}

export function clearProductChatOutboxScope(
  accountId: string,
  conversationId: string
): void {
  const key = scopeKey(accountId, conversationId);
  sessionStorage.removeItem(key);
  const index = readIndex().filter((candidate) => candidate !== key);
  if (index.length) sessionStorage.setItem(INDEX_KEY, JSON.stringify(index));
  else sessionStorage.removeItem(INDEX_KEY);
  snapshots.delete(key);
  emit(key);
  notifyListeners(disposalListeners, (listener) =>
    listener({ accountId, conversationId })
  );
}

export function clearAllProductChatOutboxes(): void {
  new Set([...readIndex(), ...storedScopeKeys()]).forEach((key) =>
    sessionStorage.removeItem(key)
  );
  sessionStorage.removeItem(INDEX_KEY);
  snapshots.clear();
  listeners.forEach((scoped) => notifyListeners(scoped));
  notifyListeners(disposalListeners, (listener) => listener(null));
}
