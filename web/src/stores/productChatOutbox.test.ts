import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  abandonOutboxTurn,
  acknowledgeRecoveryDraft,
  clearAllProductChatOutboxes,
  enqueueOutboxTurn,
  getOutboxSnapshot,
  loadProductChatOutbox,
  migrateRecoveryDraftsToScope,
  requeueRecoveryDrafts,
  retryFailedOutboxTurn,
  recoverUnsafeOutbox,
  subscribeProductChatOutbox,
  updateOutboxHead
} from "./productChatOutbox";
import { clearAllProductChatState } from "./productChatStore";

const accountId = "account-1";
const conversationId = "conversation-1";
const requestId = "11111111-1111-4111-8111-111111111111";

type EnqueueInput = Parameters<typeof enqueueOutboxTurn>[2];

function enqueue(overrides: Partial<EnqueueInput> = {}) {
  return enqueueOutboxTurn(accountId, conversationId, {
    requestId,
    message: "  hello  ",
    createdAt: "2026-07-21T00:00:00.000Z",
    ...overrides
  });
}

describe("productChatOutbox", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
    clearAllProductChatOutboxes();
  });

  it("persists a validated, trimmed turn before returning it", () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");

    const turn = enqueue();

    expect(setItem).toHaveBeenCalled();
    expect(turn.message).toBe("hello");
    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([turn]);
  });

  it("does not enqueue when session storage persistence fails", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("quota", "QuotaExceededError");
    });

    expect(() => enqueue()).toThrow(/persist/i);
    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([]);
  });

  it("caps each scope at twenty turns without evicting existing text", () => {
    for (let index = 0; index < 20; index += 1) {
      enqueue({
        requestId: `11111111-1111-4111-8111-${String(index).padStart(12, "0")}`,
        message: `message ${index}`
      });
    }

    expect(() =>
      enqueue({
        requestId: "22222222-2222-4222-8222-222222222222",
        message: "overflow"
      })
    ).toThrow(/20/);
    expect(getOutboxSnapshot(accountId, conversationId).turns).toHaveLength(20);
    expect(getOutboxSnapshot(accountId, conversationId).turns[0].message).toBe(
      "message 0"
    );
  });

  it("drops corrupt and cross-scope records while preserving old valid records without a TTL", () => {
    const key = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    sessionStorage.setItem(
      key,
      JSON.stringify({
        turns: [
          {
            accountId,
            conversationId,
            requestId,
            message: "old but valid",
            createdAt: "2001-01-01T00:00:00.000Z",
            status: "queued"
          },
          {
            accountId: "other-account",
            conversationId,
            requestId: "22222222-2222-4222-8222-222222222222",
            message: "cross scope",
            createdAt: "2026-07-21T00:00:00.000Z",
            status: "queued"
          },
          {
            accountId,
            conversationId,
            requestId: "not-a-uuid",
            message: "corrupt",
            createdAt: "2026-07-21T00:00:00.000Z",
            status: "queued"
          },
          {
            accountId,
            conversationId,
            requestId: "33333333-3333-4333-8333-333333333333",
            message: "bad name",
            companionNameAtDispatch: "\u0000",
            createdAt: "2026-07-21T00:00:00.000Z",
            status: "queued"
          }
        ],
        recoveryDrafts: []
      })
    );

    const snapshot = loadProductChatOutbox(accountId, conversationId);

    expect(snapshot.turns.map((turn) => turn.message)).toEqual([
      "old but valid"
    ]);
    expect(JSON.parse(sessionStorage.getItem(key) ?? "null").turns).toHaveLength(
      1
    );
  });

  it("converts a persisted sending head to unknown on load", () => {
    enqueue();
    updateOutboxHead(accountId, conversationId, requestId, {
      status: "sending",
      companionNameAtDispatch: "Yunqiao"
    });

    const snapshot = loadProductChatOutbox(accountId, conversationId, true);

    expect(snapshot.turns[0]).toMatchObject({
      status: "unknown",
      companionNameAtDispatch: "Yunqiao"
    });
  });

  it("sanitizes recovery drafts so unsafe request ids and extra fields cannot persist", () => {
    const key = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    sessionStorage.setItem(
      key,
      JSON.stringify({
        turns: [],
        recoveryDrafts: [
          {
            reason: "request_id_conflict",
            message: "keep text only",
            createdAt: "2026-07-21T00:00:00.000Z",
            requestId,
            accountId,
            conversationId,
            extra: "remove me"
          }
        ]
      })
    );

    const snapshot = loadProductChatOutbox(accountId, conversationId, true);

    expect(snapshot.recoveryDrafts).toEqual([
      {
        reason: "request_id_conflict",
        message: "keep text only",
        createdAt: "2026-07-21T00:00:00.000Z"
      }
    ]);
    expect(sessionStorage.getItem(key)).not.toContain("requestId");
    expect(sessionStorage.getItem(key)).not.toContain("extra");
  });

  it("bounds recovery drafts at twenty and blocks enqueue until they are acknowledged", () => {
    const key = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    sessionStorage.setItem(
      key,
      JSON.stringify({
        turns: [],
        recoveryDrafts: Array.from({ length: 25 }, (_, index) => ({
          reason: "request_id_conflict",
          message: `draft ${index}`,
          createdAt: `2026-07-21T00:00:${String(index).padStart(2, "0")}.000Z`
        }))
      })
    );

    const restored = loadProductChatOutbox(accountId, conversationId, true);

    expect(restored.recoveryDrafts).toHaveLength(20);
    expect(() => enqueue({ message: "must wait" })).toThrow(/recovery/i);
    for (let index = 0; index < 20; index += 1) {
      acknowledgeRecoveryDraft(accountId, conversationId, 0);
    }
    expect(enqueue({ message: "allowed after acknowledgement" }).message).toBe(
      "allowed after acknowledgement"
    );
  });

  it("only abandons failed or queued turns and retries failed at its original position with a new id", () => {
    enqueue({ message: "first" });
    enqueue({
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "second"
    });
    updateOutboxHead(accountId, conversationId, requestId, {
      status: "unknown"
    });
    expect(() => abandonOutboxTurn(accountId, conversationId, requestId)).toThrow(
      /unknown/i
    );
    expect(() =>
      retryFailedOutboxTurn(
        accountId,
        conversationId,
        requestId,
        "33333333-3333-4333-8333-333333333333"
      )
    ).toThrow(/failed/i);

    updateOutboxHead(accountId, conversationId, requestId, { status: "failed" });
    const retried = retryFailedOutboxTurn(
      accountId,
      conversationId,
      requestId,
      "33333333-3333-4333-8333-333333333333"
    );

    expect(retried).toMatchObject({
      requestId: "33333333-3333-4333-8333-333333333333",
      message: "first",
      status: "queued"
    });
    expect(getOutboxSnapshot(accountId, conversationId).turns.map((turn) => turn.message)).toEqual([
      "first",
      "second"
    ]);
  });

  it("participates in the existing product chat auth cleanup", () => {
    enqueue();

    clearAllProductChatState();

    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([]);
  });

  it("clears scope records even when the storage index is corrupt", () => {
    enqueue();
    sessionStorage.setItem("companion.outbox.scopes", "{broken");

    clearAllProductChatOutboxes();

    expect(
      [...Array(sessionStorage.length)].some((_, index) =>
        sessionStorage.key(index)?.startsWith("companion.outbox.")
      )
    ).toBe(false);
  });

  it("never deletes unrelated session storage keys from a corrupt index", () => {
    enqueue();
    sessionStorage.setItem("companion.access_token", "keep-token");
    sessionStorage.setItem("companion.outbox.preference", "keep-preference");
    sessionStorage.setItem(
      "companion.outbox.scopes",
      JSON.stringify([
        "companion.access_token",
        "companion.outbox.preference",
        "companion.outbox.bad/too/many"
      ])
    );

    clearAllProductChatOutboxes();

    expect(sessionStorage.getItem("companion.access_token")).toBe("keep-token");
    expect(sessionStorage.getItem("companion.outbox.preference")).toBe(
      "keep-preference"
    );
  });

  it.each(["target", "source", "index"] as const)(
    "rolls back source, target, index, cache, and notifications when migration %s storage fails",
    (failurePoint) => {
      const targetConversationId = "conversation-2";
      const sourceKey = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
      const targetKey = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(targetConversationId)}`;
      const indexKey = "companion.outbox.scopes";
      enqueue();
      recoverUnsafeOutbox(accountId, conversationId, "conversation_not_found");
      if (failurePoint === "source") {
        sessionStorage.setItem(
          targetKey,
          JSON.stringify({ turns: [], recoveryDrafts: [], opaque: "preserve" })
        );
      }
      const sourceBefore = sessionStorage.getItem(sourceKey);
      const targetBefore = sessionStorage.getItem(targetKey);
      const indexBefore = sessionStorage.getItem(indexKey);
      const sourceListener = vi.fn();
      const targetListener = vi.fn();
      const unsubscribeSource = subscribeProductChatOutbox(
        accountId,
        conversationId,
        sourceListener
      );
      const unsubscribeTarget = subscribeProductChatOutbox(
        accountId,
        targetConversationId,
        targetListener
      );
      const originalSetItem = Storage.prototype.setItem;
      const originalRemoveItem = Storage.prototype.removeItem;
      let failed = false;
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (
        this: Storage,
        key: string,
        value: string
      ) {
        if (
          !failed &&
          ((failurePoint === "target" && key === targetKey) ||
            (failurePoint === "index" && key === indexKey))
        ) {
          failed = true;
          throw new DOMException("quota", "QuotaExceededError");
        }
        return originalSetItem.call(this, key, value);
      });
      vi.spyOn(Storage.prototype, "removeItem").mockImplementation(function (
        this: Storage,
        key: string
      ) {
        if (!failed && failurePoint === "source" && key === sourceKey) {
          failed = true;
          throw new DOMException("blocked", "SecurityError");
        }
        return originalRemoveItem.call(this, key);
      });

      expect(() =>
        migrateRecoveryDraftsToScope(
          accountId,
          conversationId,
          targetConversationId,
          ["22222222-2222-4222-8222-222222222222"]
        )
      ).toThrow(/migrat/i);

      expect(sessionStorage.getItem(sourceKey)).toBe(sourceBefore);
      expect(sessionStorage.getItem(targetKey)).toBe(targetBefore);
      expect(sessionStorage.getItem(indexKey)).toBe(indexBefore);
      expect(sourceListener).not.toHaveBeenCalled();
      expect(targetListener).not.toHaveBeenCalled();
      expect(getOutboxSnapshot(accountId, conversationId).recoveryDrafts).toHaveLength(1);
      expect(getOutboxSnapshot(accountId, targetConversationId)).toEqual({
        turns: [],
        recoveryDrafts: []
      });
      unsubscribeSource();
      unsubscribeTarget();
    }
  );

  it("removes a new target before restoring the source after an index quota failure", () => {
    const targetConversationId = "conversation-2";
    const sourceKey = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    const targetKey = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(targetConversationId)}`;
    const indexKey = "companion.outbox.scopes";
    enqueue();
    recoverUnsafeOutbox(accountId, conversationId, "conversation_not_found");
    const sourceBefore = sessionStorage.getItem(sourceKey);
    const indexBefore = sessionStorage.getItem(indexKey);
    const originalSetItem = Storage.prototype.setItem;
    let failedIndex = false;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (
      this: Storage,
      key: string,
      value: string
    ) {
      if (!failedIndex && key === indexKey) {
        failedIndex = true;
        throw new DOMException("quota", "QuotaExceededError");
      }
      if (key === sourceKey && sessionStorage.getItem(targetKey) !== null) {
        throw new DOMException("target still occupies quota", "QuotaExceededError");
      }
      return originalSetItem.call(this, key, value);
    });

    expect(() =>
      migrateRecoveryDraftsToScope(
        accountId,
        conversationId,
        targetConversationId,
        ["22222222-2222-4222-8222-222222222222"]
      )
    ).toThrow(/migrat/i);

    expect(sessionStorage.getItem(sourceKey)).toBe(sourceBefore);
    expect(sessionStorage.getItem(targetKey)).toBeNull();
    expect(sessionStorage.getItem(indexKey)).toBe(indexBefore);
  });

  it("rejects duplicate request ids before recovery migration writes", () => {
    enqueue();
    enqueue({
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "second"
    });
    recoverUnsafeOutbox(accountId, conversationId, "conversation_not_found");

    expect(() =>
      migrateRecoveryDraftsToScope(
        accountId,
        conversationId,
        "conversation-2",
        [requestId, requestId]
      )
    ).toThrow(/unique/i);
    expect(getOutboxSnapshot(accountId, conversationId).recoveryDrafts).toHaveLength(2);
    expect(getOutboxSnapshot(accountId, "conversation-2")).toEqual({
      turns: [],
      recoveryDrafts: []
    });
  });

  it("lets the UI consume recovery drafts one at a time without affecting order", () => {
    enqueue({ message: "first" });
    enqueue({
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "second"
    });
    recoverUnsafeOutbox(accountId, conversationId, "request_id_conflict");

    const acknowledged = acknowledgeRecoveryDraft(
      accountId,
      conversationId,
      0
    );

    expect(acknowledged.message).toBe("first");
    expect(getOutboxSnapshot(accountId, conversationId).recoveryDrafts).toMatchObject([
      { message: "second" }
    ]);
  });

  it("atomically requeues every confirmed recovery draft in its original order", () => {
    enqueue({ message: "first" });
    enqueue({
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "second"
    });
    recoverUnsafeOutbox(accountId, conversationId, "request_id_conflict");

    const recovered = requeueRecoveryDrafts(accountId, conversationId, [
      "33333333-3333-4333-8333-333333333333",
      "44444444-4444-4444-8444-444444444444"
    ]);

    expect(recovered).toMatchObject([
      { message: "first", status: "queued" },
      { message: "second", status: "queued" }
    ]);
    expect(getOutboxSnapshot(accountId, conversationId)).toMatchObject({
      turns: [{ message: "first" }, { message: "second" }],
      recoveryDrafts: []
    });
  });

  it("retains every recovery draft when acknowledgement persistence fails", () => {
    enqueue({ message: "keep acknowledged text" });
    recoverUnsafeOutbox(accountId, conversationId, "request_id_conflict");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("quota", "QuotaExceededError");
    });

    expect(() =>
      acknowledgeRecoveryDraft(accountId, conversationId, 0)
    ).toThrow(/persist/i);
    expect(getOutboxSnapshot(accountId, conversationId).recoveryDrafts).toMatchObject([
      { message: "keep acknowledged text" }
    ]);
  });

  it("retains every recovery draft when atomic requeue persistence fails", () => {
    enqueue({ message: "keep requeue text" });
    recoverUnsafeOutbox(accountId, conversationId, "request_id_conflict");
    const scopeKey = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    const durableBefore = sessionStorage.getItem(scopeKey);
    const originalSetItem = Storage.prototype.setItem;
    let failedIndexWrite = false;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (
      this: Storage,
      key: string,
      value: string
    ) {
      if (key === "companion.outbox.scopes" && !failedIndexWrite) {
        failedIndexWrite = true;
        throw new DOMException("quota", "QuotaExceededError");
      }
      return originalSetItem.call(this, key, value);
    });

    expect(() =>
      requeueRecoveryDrafts(accountId, conversationId, [
        "33333333-3333-4333-8333-333333333333"
      ])
    ).toThrow(/persist/i);
    expect(getOutboxSnapshot(accountId, conversationId)).toMatchObject({
      turns: [],
      recoveryDrafts: [{ message: "keep requeue text" }]
    });
    expect(sessionStorage.getItem(scopeKey)).toBe(durableBefore);
  });
});
