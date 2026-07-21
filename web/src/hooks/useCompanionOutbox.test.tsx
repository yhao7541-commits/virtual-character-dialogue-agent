import { act, renderHook, waitFor } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client";
import {
  enqueueOutboxTurn,
  getOutboxSnapshot,
  updateOutboxHead
} from "../stores/productChatOutbox";
import type {
  ChatReconciliation,
  CompanionChatRequest,
  CompanionChatResponse
} from "../types";
import {
  disposeAllCompanionOutboxes,
  useCompanionOutbox
} from "./useCompanionOutbox";

const accountId = "account-1";
const conversationId = "conversation-1";
const followUpId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function resultFor(request: CompanionChatRequest): CompanionChatResponse {
  return {
    request_id: request.request_id,
    conversation_id: request.conversation_id,
    support_mode: request.support_mode ?? "neutral",
    support_mode_source: "preference_fallback",
    user_message: {
      id: `user-${request.request_id}`,
      conversation_id: request.conversation_id,
      role: "user",
      content: request.message,
      support_mode: request.support_mode ?? null,
      risk_level: null,
      response_source: null,
      created_at: "2026-07-21T00:00:00.000Z"
    },
    assistant_message: {
      id: `assistant-${request.request_id}`,
      conversation_id: request.conversation_id,
      role: "assistant",
      content: `reply:${request.message}`,
      support_mode: request.support_mode ?? null,
      risk_level: null,
      response_source: "model",
      created_at: "2026-07-21T00:00:01.000Z"
    },
    memory_proposals: []
  };
}

function trustedError(status: number, detail: string) {
  return new ApiError("error", status, detail, {
    trustedJson: true,
    detailKind: "string"
  });
}

function renderOutbox(overrides: Record<string, unknown> = {}) {
  const sendChat = vi
    .fn<(payload: CompanionChatRequest) => Promise<CompanionChatResponse>>()
    .mockImplementation(async (payload) => resultFor(payload));
  const reconcileChat = vi
    .fn<
      (requestId: string, payload: CompanionChatRequest) => Promise<ChatReconciliation>
    >()
    .mockResolvedValue({ status: "not_found" });
  const options = {
    accountId,
    conversationId,
    companionName: "Yunqiao",
    sendChat,
    reconcileChat,
    ...overrides
  };
  return { ...renderHook(() => useCompanionOutbox(options)), sendChat, reconcileChat };
}

describe("useCompanionOutbox", () => {
  beforeEach(() => {
    vi.useRealTimers();
    sessionStorage.clear();
    disposeAllCompanionOutboxes({ clearStorage: true });
  });

  afterEach(() => {
    disposeAllCompanionOutboxes({ clearStorage: true });
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("optimistically enqueues three turns but sends only the FIFO head", async () => {
    const first = deferred<CompanionChatResponse>();
    const second = deferred<CompanionChatResponse>();
    const sendChat = vi
      .fn<(payload: CompanionChatRequest) => Promise<CompanionChatResponse>>()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise)
      .mockImplementation(async (payload) => resultFor(payload));
    const onResult = vi.fn();
    const hook = renderOutbox({ sendChat, onResult });

    act(() => {
      hook.result.current.enqueue({ message: "one" });
      hook.result.current.enqueue({ message: "two" });
      hook.result.current.enqueue({ message: "three" });
    });

    expect(hook.result.current.turns.map((turn) => turn.message)).toEqual([
      "one",
      "two",
      "three"
    ]);
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(1));
    const firstPayload = sendChat.mock.calls[0][0];
    first.resolve(resultFor(firstPayload));
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(2));
    const secondPayload = sendChat.mock.calls[1][0];
    second.resolve(resultFor(secondPayload));
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(onResult).toHaveBeenCalledTimes(3));
    expect(onResult.mock.calls.map(([result]) => result.user_message.content)).toEqual([
      "one",
      "two",
      "three"
    ]);
  });

  it("reuses one in-flight request across StrictMode remounts", async () => {
    const pending = deferred<CompanionChatResponse>();
    const sendChat = vi.fn().mockReturnValue(pending.promise);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <StrictMode>{children}</StrictMode>
    );
    const first = renderHook(
      () =>
        useCompanionOutbox({
          accountId,
          conversationId,
          companionName: "Yunqiao",
          sendChat,
          reconcileChat: vi.fn()
        }),
      { wrapper }
    );
    act(() => first.result.current.enqueue({ message: "hello" }));
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(1));
    first.unmount();

    const second = renderHook(() =>
      useCompanionOutbox({
        accountId,
        conversationId,
        companionName: "Yunqiao",
        sendChat,
        reconcileChat: vi.fn()
      })
    );

    expect(sendChat).toHaveBeenCalledTimes(1);
    const payload = sendChat.mock.calls[0][0];
    pending.resolve(resultFor(payload));
    await waitFor(() => expect(second.result.current.turns).toEqual([]));
  });

  it("notifies the successful result before deleting the head and then advances", async () => {
    const onResult = vi.fn((result: CompanionChatResponse) => {
      expect(getOutboxSnapshot(accountId, conversationId).turns[0].message).toBe(
        result.user_message.content
      );
    });
    const hook = renderOutbox({ onResult });
    act(() => {
      hook.result.current.enqueue({ message: "first" });
      hook.result.current.enqueue({ message: "second" });
    });

    await waitFor(() => expect(onResult).toHaveBeenCalledTimes(2));
    expect(hook.sendChat.mock.calls.map(([payload]) => payload.message)).toEqual([
      "first",
      "second"
    ]);
  });

  it("does not apply an official result twice when durable head removal fails once", async () => {
    const onResult = vi.fn();
    const reconcileChat = vi.fn(
      async (_requestId: string, payload: CompanionChatRequest) => ({
        status: "succeeded" as const,
        result: resultFor(payload)
      })
    );
    const originalSetItem = Storage.prototype.setItem;
    let failedRemoval = false;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (
      this: Storage,
      key: string,
      value: string
    ) {
      if (
        !failedRemoval &&
        key.startsWith("companion.outbox.") &&
        key !== "companion.outbox.scopes" &&
        (JSON.parse(value) as { turns: unknown[] }).turns.length === 0
      ) {
        failedRemoval = true;
        throw new DOMException("quota", "QuotaExceededError");
      }
      return originalSetItem.call(this, key, value);
    });
    const hook = renderOutbox({ onResult, reconcileChat });
    act(() => hook.result.current.enqueue({ message: "apply once" }));
    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("unknown"));
    expect(onResult).toHaveBeenCalledTimes(1);
    vi.restoreAllMocks();

    await act(async () => hook.result.current.reconcileNow());

    expect(onResult).toHaveBeenCalledTimes(1);
    expect(hook.result.current.turns).toEqual([]);
  });

  it("does not freeze queued names and persists the latest valid name before dispatch", async () => {
    const pending = deferred<CompanionChatResponse>();
    const secondPending = deferred<CompanionChatResponse>();
    const sendChat = vi
      .fn<(payload: CompanionChatRequest) => Promise<CompanionChatResponse>>()
      .mockImplementationOnce(() => pending.promise)
      .mockImplementationOnce(() => secondPending.promise);
    const { result, rerender } = renderHook(
      ({ companionName }) =>
        useCompanionOutbox({
          accountId,
          conversationId,
          companionName,
          sendChat,
          reconcileChat: vi.fn()
        }),
      { initialProps: { companionName: "First name" } }
    );
    act(() => {
      result.current.enqueue({ message: "active" });
      result.current.enqueue({ message: "queued" });
    });
    expect(result.current.turns[1].companionNameAtDispatch).toBeUndefined();
    rerender({ companionName: "Latest name" });

    const firstPayload = sendChat.mock.calls[0][0];
    pending.resolve(resultFor(firstPayload));
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(2));

    expect(result.current.turns[0]).toMatchObject({
      message: "queued",
      status: "sending",
      companionNameAtDispatch: "Latest name"
    });
  });

  it("classifies uncertain send failures as unknown, reconciles, and never skips the head", async () => {
    vi.useFakeTimers();
    const sendChat = vi.fn().mockRejectedValue(trustedError(503, "follow_up_not_found"));
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "in_progress",
      retry_after_seconds: 1
    });
    const hook = renderOutbox({ sendChat, reconcileChat });
    act(() => {
      hook.result.current.enqueue({ message: "first" });
      hook.result.current.enqueue({ message: "second" });
    });
    await act(async () => Promise.resolve());

    expect(hook.result.current.turns[0].status).toBe("unknown");
    expect(sendChat).toHaveBeenCalledTimes(1);
    await act(async () => vi.advanceTimersByTimeAsync(2000));
    expect(reconcileChat).toHaveBeenCalledTimes(1);
    expect(sendChat).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["network", new ApiError("offline", 0)],
    ["timeout", new ApiError("timeout", 408)],
    ["rate limit", new ApiError("rate", 429)],
    ["gateway", new ApiError("gateway", 502)],
    ["other server", new ApiError("server", 500)],
    ["abort or parse", new SyntaxError("invalid response")],
    [
      "untrusted html",
      new ApiError("html", 422, null, {
        trustedJson: false,
        detailKind: "invalid"
      })
    ]
  ])("keeps %s failures unknown", async (_label, error) => {
    const hook = renderOutbox({ sendChat: vi.fn().mockRejectedValue(error) });
    act(() => hook.result.current.enqueue({ message: "preserve me" }));

    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("unknown"));
  });

  it("treats only a trusted FastAPI 422 validation array as a no-claim failure", async () => {
    const error = new ApiError("invalid", 422, null, {
      trustedJson: true,
      detailKind: "validation"
    });
    const hook = renderOutbox({ sendChat: vi.fn().mockRejectedValue(error) });
    act(() => hook.result.current.enqueue({ message: "needs editing" }));

    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("failed"));
    expect(hook.result.current.error).toMatchObject({
      code: "validation_failed",
      action: "edit_and_retry"
    });
  });

  it("re-sends not_found with the byte-equivalent payload and request id", async () => {
    const original = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "same payload",
      supportMode: "comfort",
      followUpMemoryId: followUpId,
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, original.requestId, {
      status: "unknown",
      companionNameAtDispatch: "Old name"
    });
    const reconcileChat = vi.fn().mockResolvedValue({ status: "not_found" });
    const sendChat = vi.fn(async (payload) => resultFor(payload));
    const hook = renderOutbox({ sendChat, reconcileChat });

    await act(async () => hook.result.current.reconcileNow());

    const reconcilePayload = reconcileChat.mock.calls[0][1];
    const resendPayload = sendChat.mock.calls[0][0];
    expect(JSON.stringify(resendPayload)).toBe(JSON.stringify(reconcilePayload));
    expect(resendPayload).toMatchObject({
      request_id: original.requestId,
      message: "same payload",
      support_mode: "comfort",
      follow_up_memory_id: followUpId
    });
  });

  it("handles succeeded and failed reconciliation without issuing chat for the unknown head", async () => {
    const first = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "unknown",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, first.requestId, {
      status: "unknown"
    });
    enqueueOutboxTurn(accountId, conversationId, {
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "next",
      createdAt: "2026-07-21T00:00:01.000Z"
    });
    const succeeded = resultFor({
      conversation_id: conversationId,
      request_id: first.requestId,
      message: first.message
    });
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "succeeded",
      result: succeeded
    });
    const onResult = vi.fn();
    const hook = renderOutbox({ reconcileChat, onResult });

    await act(async () => hook.result.current.reconcileNow());
    await waitFor(() => expect(onResult).toHaveBeenCalledWith(succeeded));
    expect(hook.sendChat).toHaveBeenCalledTimes(1);
    expect(hook.sendChat.mock.calls[0][0].message).toBe("next");

    disposeAllCompanionOutboxes({ clearStorage: true });
    const failed = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "33333333-3333-4333-8333-333333333333",
      message: "failed",
      createdAt: "2026-07-21T00:00:02.000Z"
    });
    updateOutboxHead(accountId, conversationId, failed.requestId, {
      status: "unknown"
    });
    const failedHook = renderOutbox({
      reconcileChat: vi.fn().mockResolvedValue({
        status: "failed",
        failure_code: "request_abandoned"
      })
    });
    await act(async () => failedHook.result.current.reconcileNow());
    expect(failedHook.result.current.turns[0].status).toBe("failed");
    expect(failedHook.sendChat).not.toHaveBeenCalled();
  });

  it("pauses automatic reconciliation offline but allows manual reconciliation", async () => {
    vi.useFakeTimers();
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);
    const turn = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "unknown",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, turn.requestId, {
      status: "unknown"
    });
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "in_progress",
      retry_after_seconds: 30
    });
    const hook = renderOutbox({ reconcileChat });

    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    expect(reconcileChat).not.toHaveBeenCalled();
    await act(async () => hook.result.current.reconcileNow());
    expect(reconcileChat).toHaveBeenCalledTimes(1);
  });

  it("uses the bounded 2/4/8/16/30 second local reconciliation backoff", async () => {
    vi.useFakeTimers();
    const turn = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "unknown",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, turn.requestId, {
      status: "unknown"
    });
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "in_progress",
      retry_after_seconds: 1
    });
    renderOutbox({ reconcileChat });

    for (const [index, delay] of [2_000, 4_000, 8_000, 16_000, 30_000].entries()) {
      await act(async () => vi.advanceTimersByTimeAsync(delay - 1));
      expect(reconcileChat).toHaveBeenCalledTimes(index);
      await act(async () => vi.advanceTimersByTimeAsync(1));
      expect(reconcileChat).toHaveBeenCalledTimes(index + 1);
    }
    await act(async () => vi.advanceTimersByTimeAsync(30_000));
    expect(reconcileChat).toHaveBeenCalledTimes(6);
  });

  it("moves conflicts and missing conversations to ordered recovery drafts without old ids", async () => {
    const onRebuildConversation = vi.fn();
    const hook = renderOutbox({
      sendChat: vi.fn().mockRejectedValue(trustedError(404, "conversation_not_found")),
      onRebuildConversation
    });
    act(() => {
      hook.result.current.enqueue({ message: "one" });
      hook.result.current.enqueue({ message: "two", supportMode: "listen" });
    });
    await waitFor(() => expect(onRebuildConversation).toHaveBeenCalledTimes(1));
    expect(hook.result.current.turns).toEqual([]);
    expect(hook.result.current.recoveryDrafts.map((draft) => draft.message)).toEqual([
      "one",
      "two"
    ]);
    expect(JSON.stringify(hook.result.current.recoveryDrafts)).not.toContain(
      "requestId"
    );

    disposeAllCompanionOutboxes({ clearStorage: true });
    const conflictHook = renderOutbox({
      sendChat: vi.fn().mockRejectedValue(trustedError(409, "request_id_conflict"))
    });
    act(() => conflictHook.result.current.enqueue({ message: "safe text" }));
    await waitFor(() => expect(conflictHook.result.current.turns).toEqual([]));
    expect(conflictHook.result.current.recoveryDrafts[0]).toMatchObject({
      message: "safe text",
      reason: "request_id_conflict"
    });
  });

  it("marks an invalid follow-up failed, removes the claim, and retries only with a new id", async () => {
    const sendChat = vi
      .fn()
      .mockRejectedValueOnce(trustedError(404, "follow_up_not_found"))
      .mockImplementation(async (payload) => resultFor(payload));
    const hook = renderOutbox({ sendChat });
    let oldId = "";
    act(() => {
      oldId = hook.result.current.enqueue({
        message: "follow up",
        followUpMemoryId: followUpId
      }).requestId;
    });
    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("failed"));
    expect(hook.result.current.turns[0].followUpMemoryId).toBeUndefined();
    act(() => hook.result.current.retryFailed(oldId));
    await waitFor(() => expect(sendChat).toHaveBeenCalledTimes(2));
    expect(sendChat.mock.calls[1][0].request_id).not.toBe(oldId);
    expect(sendChat.mock.calls[1][0].follow_up_memory_id).toBeUndefined();
  });

  it("invalidates late promises after explicit account disposal", async () => {
    const pending = deferred<CompanionChatResponse>();
    const onResult = vi.fn();
    const hook = renderOutbox({
      sendChat: vi.fn().mockReturnValue(pending.promise),
      onResult
    });
    act(() => hook.result.current.enqueue({ message: "old account" }));
    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("sending"));

    act(() => disposeAllCompanionOutboxes({ clearStorage: true }));
    pending.resolve(
      resultFor({
        conversation_id: conversationId,
        request_id: "11111111-1111-4111-8111-111111111111",
        message: "old account"
      })
    );
    await act(async () => Promise.resolve());

    expect(onResult).not.toHaveBeenCalled();
    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([]);
  });
});
