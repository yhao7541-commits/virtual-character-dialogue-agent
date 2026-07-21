import { ApiError } from "../api/client";
import {
  createConversation,
  reconcileCompanionChat,
  sendCompanionChat
} from "../api/companionApi";
import {
  acknowledgeRecoveryDraft,
  abandonOutboxTurn,
  clearAllProductChatOutboxes,
  clearProductChatOutboxScope,
  enqueueOutboxTurn,
  getOutboxSnapshot,
  migrateRecoveryDraftsToScope,
  recoverUnsafeOutbox,
  registerProductChatOutboxDisposal,
  requeueRecoveryDrafts,
  removeOutboxHead,
  retryFailedOutboxTurn,
  subscribeProductChatOutbox,
  updateOutboxHead,
  type OutboxTurn,
  type RecoveryDraft
} from "../stores/productChatOutbox";
import type {
  ChatReconciliation,
  CompanionChatRequest,
  CompanionChatResponse,
  SupportPreference
} from "../types";
import {
  normalizeCompanionName,
  validateCompanionName
} from "../utils/companionName";

export type CompanionOutboxStatus =
  | "idle"
  | "queued"
  | "sending"
  | "unknown"
  | "reconciling"
  | "failed";

export type CompanionOutboxError = {
  code: string;
  action:
    | "retry"
    | "edit_and_retry"
    | "complete_onboarding"
    | "rebuild_conversation"
    | "confirm_without_follow_up"
    | "recover_drafts";
};

export type CompanionOutboxSnapshot = {
  turns: readonly OutboxTurn[];
  recoveryDrafts: readonly RecoveryDraft[];
  status: CompanionOutboxStatus;
  error: CompanionOutboxError | null;
};

export type CompanionOutboxRuntime = {
  companionName: string;
  sendChat?: (
    payload: CompanionChatRequest
  ) => Promise<CompanionChatResponse>;
  reconcileChat?: (
    requestId: string,
    payload: CompanionChatRequest
  ) => Promise<ChatReconciliation>;
  recreateConversation?: () => Promise<string>;
};

export type CompanionOutboxCallbacks = {
  onResult?: (result: CompanionChatResponse) => void;
  onRebuildConversation?: (drafts: readonly RecoveryDraft[]) => void;
  onScopeMigrated?: (scope: {
    accountId: string;
    previousConversationId: string;
    conversationId: string;
  }) => void;
  onUnauthorized?: () => void;
  onError?: (error: CompanionOutboxError) => void;
};

type EnqueueInput = {
  message: string;
  supportMode?: SupportPreference;
  followUpMemoryId?: string;
  createdAt?: string;
};

const BACKOFF_MS = [2_000, 4_000, 8_000, 16_000, 30_000] as const;
const registry = new Map<string, CompanionOutboxController>();

function notifySafely<T>(
  callbacks: Iterable<T>,
  notify: (callbacks: T) => unknown
): void {
  for (const callback of callbacks) {
    try {
      const result = notify(callback);
      if (
        result &&
        (typeof result === "object" || typeof result === "function") &&
        "then" in result
      ) {
        void Promise.resolve(result).catch(() => undefined);
      }
    } catch {
      // View callbacks cannot interrupt durable state convergence.
    }
  }
}

function registryKey(accountId: string, conversationId: string): string {
  return `${accountId}\u0000${conversationId}`;
}

function payloadFor(turn: OutboxTurn): CompanionChatRequest {
  return {
    conversation_id: turn.conversationId,
    request_id: turn.requestId,
    message: turn.message,
    ...(turn.supportMode ? { support_mode: turn.supportMode } : {}),
    ...(turn.followUpMemoryId
      ? { follow_up_memory_id: turn.followUpMemoryId }
      : {})
  };
}

type ErrorDisposition =
  | { kind: "unknown"; code: string }
  | { kind: "failed"; code: string; action: CompanionOutboxError["action"] }
  | { kind: "follow_up_invalid"; code: string }
  | { kind: "rebuild"; code: string }
  | { kind: "corrupt"; code: string }
  | { kind: "unauthorized"; code: string };

function classifyError(error: unknown): ErrorDisposition {
  if (!(error instanceof ApiError)) {
    return { kind: "unknown", code: "unknown_outcome" };
  }
  if (error.status === 401) {
    return { kind: "unauthorized", code: "unauthorized" };
  }
  if (
    error.status === 0 ||
    error.status === 408 ||
    error.status === 429 ||
    error.status === 502 ||
    error.status === 503 ||
    error.status === 504 ||
    error.status >= 500
  ) {
    return { kind: "unknown", code: "unknown_outcome" };
  }
  if (!error.response.trustedJson) {
    return { kind: "unknown", code: "untrusted_error_response" };
  }
  if (
    error.status === 422 &&
    error.response.detailKind === "validation"
  ) {
    return {
      kind: "failed",
      code: "validation_failed",
      action: "edit_and_retry"
    };
  }
  if (error.response.detailKind !== "string" || !error.detail) {
    return { kind: "unknown", code: "invalid_error_schema" };
  }
  if (error.status === 403 && error.detail === "onboarding_required") {
    return {
      kind: "failed",
      code: error.detail,
      action: "complete_onboarding"
    };
  }
  if (error.status === 404 && error.detail === "conversation_not_found") {
    return { kind: "rebuild", code: error.detail };
  }
  if (error.status === 404 && error.detail === "follow_up_not_found") {
    return { kind: "follow_up_invalid", code: error.detail };
  }
  if (error.status === 409 && error.detail === "request_id_conflict") {
    return { kind: "corrupt", code: error.detail };
  }
  if (error.status === 409 && error.detail === "request_abandoned") {
    return {
      kind: "failed",
      code: error.detail,
      action: "retry"
    };
  }
  if (
    error.status === 409 &&
    (error.detail === "request_in_progress" ||
      error.detail === "conversation_unavailable" ||
      error.detail === "follow_up_unavailable")
  ) {
    return { kind: "unknown", code: error.detail };
  }
  return { kind: "unknown", code: "unclassified_error" };
}

export class CompanionOutboxController {
  private generation = 0;
  private operation: Promise<void> | null = null;
  private timer: number | null = null;
  private backoffIndex = 0;
  private disposed = false;
  private runtime: Required<
    Pick<
      CompanionOutboxRuntime,
      "sendChat" | "reconcileChat" | "recreateConversation"
    >
  > & { companionName: string } = {
    companionName: "",
    sendChat: sendCompanionChat,
    reconcileChat: reconcileCompanionChat,
    recreateConversation: async () => (await createConversation()).id
  };
  private readonly listeners = new Set<() => void>();
  private readonly callbacks = new Set<CompanionOutboxCallbacks>();
  private readonly deliveredRequestIds = new Set<string>();
  private unsubscribeStore: () => void;
  private snapshot: CompanionOutboxSnapshot;

  constructor(
    readonly accountId: string,
    readonly conversationId: string
  ) {
    const stored = getOutboxSnapshot(accountId, conversationId);
    this.snapshot = {
      ...stored,
      status: this.statusFromHead(stored.turns[0]),
      error: null
    };
    this.unsubscribeStore = subscribeProductChatOutbox(
      accountId,
      conversationId,
      () => this.refresh()
    );
  }

  configure(runtime: CompanionOutboxRuntime): void {
    this.runtime = {
      companionName: runtime.companionName,
      sendChat: runtime.sendChat ?? sendCompanionChat,
      reconcileChat: runtime.reconcileChat ?? reconcileCompanionChat,
      recreateConversation:
        runtime.recreateConversation ??
        (async () => (await createConversation()).id)
    };
  }

  getSnapshot = (): CompanionOutboxSnapshot => this.snapshot;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
      this.releaseIfIdle();
    };
  };

  attach(callbacks: CompanionOutboxCallbacks): () => void {
    this.callbacks.add(callbacks);
    this.start();
    return () => {
      this.callbacks.delete(callbacks);
      this.releaseIfIdle();
    };
  }

  start(): void {
    if (!this.disposed) this.kick();
  }

  enqueue(input: EnqueueInput): OutboxTurn {
    const startsNewHead =
      getOutboxSnapshot(this.accountId, this.conversationId).turns.length === 0;
    const turn = enqueueOutboxTurn(this.accountId, this.conversationId, {
      requestId: crypto.randomUUID(),
      message: input.message,
      ...(input.supportMode ? { supportMode: input.supportMode } : {}),
      ...(input.followUpMemoryId
        ? { followUpMemoryId: input.followUpMemoryId }
        : {}),
      createdAt: input.createdAt ?? new Date().toISOString()
    });
    if (startsNewHead) this.resetBackoff();
    this.kick();
    return turn;
  }

  retryFailed(requestId: string): OutboxTurn {
    const replacesHead =
      getOutboxSnapshot(this.accountId, this.conversationId).turns[0]
        ?.requestId === requestId;
    const turn = retryFailedOutboxTurn(
      this.accountId,
      this.conversationId,
      requestId,
      crypto.randomUUID()
    );
    this.deliveredRequestIds.delete(requestId);
    if (replacesHead) this.resetBackoff();
    this.setError(null);
    this.kick();
    return turn;
  }

  abandon(requestId: string): void {
    const abandonsHead =
      getOutboxSnapshot(this.accountId, this.conversationId).turns[0]
        ?.requestId === requestId;
    abandonOutboxTurn(
      this.accountId,
      this.conversationId,
      requestId
    );
    this.deliveredRequestIds.delete(requestId);
    if (abandonsHead) this.resetBackoff();
    this.setError(null);
    this.kick();
  }

  acknowledgeRecovery(index: number): RecoveryDraft {
    const draft = acknowledgeRecoveryDraft(
      this.accountId,
      this.conversationId,
      index
    );
    this.kick();
    return draft;
  }

  recoverDrafts(): readonly OutboxTurn[] {
    const current = getOutboxSnapshot(this.accountId, this.conversationId);
    const recovered = requeueRecoveryDrafts(
      this.accountId,
      this.conversationId,
      current.recoveryDrafts.map(() => crypto.randomUUID())
    );
    this.resetBackoff();
    this.setError(null);
    this.kick();
    return recovered;
  }

  async reconcileNow(): Promise<void> {
    if (this.disposed || this.operation) {
      return this.operation ?? Promise.resolve();
    }
    const head = getOutboxSnapshot(this.accountId, this.conversationId).turns[0];
    if (!head || head.status !== "unknown") return;
    this.clearTimer();
    return this.runReconciliation(head);
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.generation += 1;
    this.clearTimer();
    this.unsubscribeStore();
    this.listeners.clear();
    this.callbacks.clear();
  }

  private refresh(): void {
    if (this.disposed) return;
    const stored = getOutboxSnapshot(this.accountId, this.conversationId);
    this.snapshot = {
      ...stored,
      status:
        this.operation && stored.turns[0]?.status === "unknown"
          ? "reconciling"
          : this.statusFromHead(stored.turns[0]),
      error: this.snapshot.error
    };
    notifySafely(this.listeners, (listener) => listener());
  }

  private statusFromHead(head: OutboxTurn | undefined): CompanionOutboxStatus {
    if (!head) return "idle";
    return head.status;
  }

  private setError(error: CompanionOutboxError | null): void {
    if (this.disposed) return;
    this.snapshot = { ...this.snapshot, error };
    notifySafely(this.listeners, (listener) => listener());
    if (error) {
      notifySafely(this.callbacks, (callbacks) => callbacks.onError?.(error));
    }
  }

  private isCurrent(generation: number, requestId: string): boolean {
    return (
      !this.disposed &&
      this.generation === generation &&
      getOutboxSnapshot(this.accountId, this.conversationId).turns[0]
        ?.requestId === requestId
    );
  }

  private ownsScope(generation: number): boolean {
    return (
      !this.disposed &&
      this.generation === generation &&
      registry.get(registryKey(this.accountId, this.conversationId)) === this
    );
  }

  private kick(): void {
    if (this.disposed || this.operation || this.timer !== null) return;
    const stored = getOutboxSnapshot(this.accountId, this.conversationId);
    if (stored.recoveryDrafts.length > 0) return;
    const head = stored.turns[0];
    if (!head || head.status === "failed") return;
    if (head.status === "queued") {
      this.runSend(head);
      return;
    }
    if (head.status === "unknown") {
      this.scheduleReconciliation();
    }
  }

  private runSend(head: OutboxTurn): Promise<void> {
    const generation = this.generation;
    const name = normalizeCompanionName(this.runtime.companionName);
    if (validateCompanionName(name) !== null) {
      updateOutboxHead(this.accountId, this.conversationId, head.requestId, {
        status: "failed"
      });
      this.resetBackoff();
      this.setError({
        code: "invalid_companion_name",
        action: "complete_onboarding"
      });
      return Promise.resolve();
    }
    const sending = updateOutboxHead(
      this.accountId,
      this.conversationId,
      head.requestId,
      { status: "sending", companionNameAtDispatch: name }
    );
    const payload = payloadFor(sending);
    const promise = this.runtime
      .sendChat(payload)
      .then((result) =>
        this.completeSuccess(generation, sending.requestId, result)
      )
      .catch((error) => this.handleError(generation, sending.requestId, error))
      .finally(() => this.finishOperation(generation));
    this.operation = promise;
    this.refresh();
    return promise;
  }

  private runReconciliation(head: OutboxTurn): Promise<void> {
    const generation = this.generation;
    const payload = payloadFor(head);
    const promise = this.runtime
      .reconcileChat(head.requestId, payload)
      .then((reconciliation) =>
        this.handleReconciliation(generation, head, payload, reconciliation)
      )
      .catch((error) => this.handleError(generation, head.requestId, error))
      .finally(() => this.finishOperation(generation));
    this.operation = promise;
    this.refresh();
    return promise;
  }

  private async handleReconciliation(
    generation: number,
    head: OutboxTurn,
    payload: CompanionChatRequest,
    reconciliation: ChatReconciliation
  ): Promise<void> {
    if (!this.isCurrent(generation, head.requestId)) return;
    if (reconciliation.status === "not_found") {
      updateOutboxHead(this.accountId, this.conversationId, head.requestId, {
        status: "sending"
      });
      try {
        const result = await this.runtime.sendChat(payload);
        this.completeSuccess(generation, head.requestId, result);
      } catch (error) {
        await this.handleError(generation, head.requestId, error, true);
      }
      return;
    }
    if (reconciliation.status === "in_progress") {
      const delay = Math.max(
        reconciliation.retry_after_seconds * 1000,
        BACKOFF_MS[Math.min(this.backoffIndex, BACKOFF_MS.length - 1)]
      );
      this.scheduleReconciliation(delay);
      return;
    }
    if (reconciliation.status === "failed") {
      updateOutboxHead(this.accountId, this.conversationId, head.requestId, {
        status: "failed"
      });
      this.resetBackoff();
      this.setError({ code: reconciliation.failure_code, action: "retry" });
      return;
    }
    if (reconciliation.status === "succeeded") {
      this.completeSuccess(generation, head.requestId, reconciliation.result);
      return;
    }
    updateOutboxHead(this.accountId, this.conversationId, head.requestId, {
      status: "unknown"
    });
  }

  private completeSuccess(
    generation: number,
    requestId: string,
    result: CompanionChatResponse
  ): void {
    if (!this.isCurrent(generation, requestId)) return;
    if (!this.deliveredRequestIds.has(requestId)) {
      this.deliveredRequestIds.add(requestId);
      notifySafely(this.callbacks, (callbacks) => callbacks.onResult?.(result));
    }
    if (!this.isCurrent(generation, requestId)) return;
    removeOutboxHead(this.accountId, this.conversationId, requestId);
    this.deliveredRequestIds.delete(requestId);
    this.resetBackoff();
    this.setError(null);
  }

  private async handleError(
    generation: number,
    requestId: string,
    error: unknown,
    afterNotFound = false
  ): Promise<void> {
    if (!this.isCurrent(generation, requestId)) return;
    let disposition = classifyError(error);
    if (
      afterNotFound &&
      disposition.kind === "unknown" &&
      disposition.code === "conversation_unavailable"
    ) {
      disposition = { kind: "rebuild", code: disposition.code };
    } else if (
      afterNotFound &&
      disposition.kind === "unknown" &&
      disposition.code === "follow_up_unavailable"
    ) {
      disposition = { kind: "follow_up_invalid", code: disposition.code };
    }
    if (disposition.kind === "unauthorized") {
      this.resetBackoff();
      notifySafely(this.callbacks, (callbacks) => callbacks.onUnauthorized?.());
      disposeAllCompanionOutboxes({ clearStorage: true });
      return;
    }
    if (disposition.kind === "rebuild") {
      this.resetBackoff();
      const drafts = recoverUnsafeOutbox(
        this.accountId,
        this.conversationId,
        "conversation_not_found"
      );
      const outboxError = {
        code: disposition.code,
        action: "rebuild_conversation" as const
      };
      this.setError(outboxError);
      const callbacksAtRebuild = [...this.callbacks];
      notifySafely(callbacksAtRebuild, (callbacks) =>
        callbacks.onRebuildConversation?.(drafts)
      );
      try {
        const nextConversationId = await this.runtime.recreateConversation();
        if (!this.ownsScope(generation)) return;
        if (
          !nextConversationId.trim() ||
          nextConversationId === this.conversationId
        ) {
          throw new Error("Conversation recreation returned an invalid scope");
        }
        const callbacksAtMigration = [...this.callbacks];
        migrateRecoveryDraftsToScope(
          this.accountId,
          this.conversationId,
          nextConversationId,
          drafts.map(() => crypto.randomUUID())
        );
        notifySafely(callbacksAtMigration, (callbacks) =>
          callbacks.onScopeMigrated?.({
            accountId: this.accountId,
            previousConversationId: this.conversationId,
            conversationId: nextConversationId
          })
        );
      } catch {
        // Recovery drafts remain durable for explicit retry or confirmation.
      }
      return;
    }
    if (disposition.kind === "corrupt") {
      this.resetBackoff();
      recoverUnsafeOutbox(
        this.accountId,
        this.conversationId,
        "request_id_conflict"
      );
      this.setError({ code: disposition.code, action: "recover_drafts" });
      return;
    }
    if (disposition.kind === "follow_up_invalid") {
      updateOutboxHead(this.accountId, this.conversationId, requestId, {
        status: "failed",
        followUpMemoryId: undefined
      });
      this.resetBackoff();
      this.setError({
        code: disposition.code,
        action: "confirm_without_follow_up"
      });
      return;
    }
    if (disposition.kind === "failed") {
      updateOutboxHead(this.accountId, this.conversationId, requestId, {
        status: "failed"
      });
      this.resetBackoff();
      this.setError({ code: disposition.code, action: disposition.action });
      return;
    }
    updateOutboxHead(this.accountId, this.conversationId, requestId, {
      status: "unknown"
    });
    this.setError({ code: disposition.code, action: "retry" });
  }

  private finishOperation(generation: number): void {
    if (this.generation !== generation || this.disposed) return;
    this.operation = null;
    this.refresh();
    this.kick();
    this.releaseIfIdle();
  }

  private scheduleReconciliation(minimumDelay?: number): void {
    if (this.disposed || this.timer !== null) return;
    if (!navigator.onLine) return;
    const localDelay =
      BACKOFF_MS[Math.min(this.backoffIndex, BACKOFF_MS.length - 1)];
    const delay = Math.max(localDelay, minimumDelay ?? 0);
    this.backoffIndex = Math.min(this.backoffIndex + 1, BACKOFF_MS.length - 1);
    this.timer = window.setTimeout(() => {
      this.timer = null;
      if (!navigator.onLine) return;
      const head = getOutboxSnapshot(
        this.accountId,
        this.conversationId
      ).turns[0];
      if (head?.status === "unknown") this.runReconciliation(head);
    }, delay);
  }

  private clearTimer(): void {
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
  }

  private resetBackoff(): void {
    this.backoffIndex = 0;
  }

  private releaseIfIdle(): void {
    if (
      this.disposed ||
      this.listeners.size > 0 ||
      this.callbacks.size > 0 ||
      this.operation ||
      this.timer !== null
    ) {
      return;
    }
    const stored = getOutboxSnapshot(this.accountId, this.conversationId);
    if (stored.turns.length > 0 || stored.recoveryDrafts.length > 0) return;
    const key = registryKey(this.accountId, this.conversationId);
    if (registry.get(key) !== this) return;
    registry.delete(key);
    this.dispose();
  }
}

export function getCompanionOutboxController(
  accountId: string,
  conversationId: string
): CompanionOutboxController {
  const key = registryKey(accountId, conversationId);
  const existing = registry.get(key);
  if (existing) return existing;
  const controller = new CompanionOutboxController(accountId, conversationId);
  registry.set(key, controller);
  return controller;
}

export function disposeCompanionOutboxScope(
  accountId: string,
  conversationId: string,
  options: { clearStorage?: boolean } = {}
): void {
  const key = registryKey(accountId, conversationId);
  registry.get(key)?.dispose();
  registry.delete(key);
  if (options.clearStorage) {
    clearProductChatOutboxScope(accountId, conversationId);
  }
}

export function disposeAllCompanionOutboxes(
  options: { clearStorage?: boolean } = {}
): void {
  [...registry.values()].forEach((controller) => controller.dispose());
  registry.clear();
  if (options.clearStorage) clearAllProductChatOutboxes();
}

registerProductChatOutboxDisposal((scope) => {
  if (scope) {
    disposeCompanionOutboxScope(scope.accountId, scope.conversationId);
  } else {
    disposeAllCompanionOutboxes();
  }
});

if (typeof window !== "undefined") {
  window.addEventListener("online", () => {
    registry.forEach((controller) => controller.start());
  });
}
