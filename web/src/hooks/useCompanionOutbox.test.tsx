import { act, renderHook, waitFor } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest } from "../api/client";
import { sendCompanionChat } from "../api/companionApi";
import {
  enqueueOutboxTurn,
  getOutboxSnapshot,
  loadProductChatOutbox,
  recoverUnsafeOutbox,
  updateOutboxHead
} from "../stores/productChatOutbox";
import { clearAuth, setAuth } from "../stores/authStore";
import type {
  ChatReconciliation,
  CompanionChatRequest,
  CompanionChatResponse
} from "../types";
import {
  getCompanionOutboxController,
  type CompanionOutboxRuntime
} from "./companionOutboxScheduler";
import {
  disposeAllCompanionOutboxes,
  disposeCompanionOutboxScope,
  useCompanionOutbox,
  type UseCompanionOutboxOptions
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

function authenticate(id: string) {
  setAuth({
    access_token: `token-${id}`,
    token_type: "bearer",
    user: {
      id,
      email: `${id}@example.com`,
      companion_name: "Yunqiao",
      support_preference: "listen",
      onboarding_complete: true
    }
  });
}

type ChatSender = NonNullable<CompanionOutboxRuntime["sendChat"]>;
type ChatReconciler = NonNullable<CompanionOutboxRuntime["reconcileChat"]>;

function renderOutbox(overrides: Partial<UseCompanionOutboxOptions> = {}) {
  const sendChat = vi
    .fn<ChatSender>()
    .mockImplementation(
      overrides.sendChat ?? (async (request) => resultFor(request))
    );
  const reconcileChat = vi
    .fn<ChatReconciler>()
    .mockImplementation(
      overrides.reconcileChat ??
        (async () => ({ status: "not_found" as const }))
    );
  const options: UseCompanionOutboxOptions = {
    accountId,
    conversationId,
    companionName: "Yunqiao",
    ...overrides,
    sendChat,
    reconcileChat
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
    clearAuth();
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

  it.each(["malformed", "wrong-id", "redirected"] as const)(
    "keeps a %s 200 chat response unknown instead of acknowledging the head",
    async (kind) => {
      const fetchMock = vi.fn(async (_path: string, init: RequestInit) => {
        const request = JSON.parse(String(init.body)) as CompanionChatRequest;
        const valid = resultFor(request);
        const body =
          kind === "malformed"
            ? { request_id: request.request_id }
            : kind === "wrong-id"
              ? { ...valid, request_id: "wrong-request" }
              : valid;
        const response = new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" }
        });
        Object.defineProperty(response, "url", {
          value:
            kind === "redirected"
              ? `${window.location.origin}/api/v1/redirected`
              : `${window.location.origin}/api/v1/chat`
        });
        return response;
      });
      vi.stubGlobal("fetch", fetchMock);
      const reconcileChat = vi.fn<ChatReconciler>();
      const hook = renderOutbox({ sendChat: sendCompanionChat, reconcileChat });

      act(() => hook.result.current.enqueue({ message: "keep durable" }));

      await waitFor(() =>
        expect(hook.result.current.turns[0].status).toBe("unknown")
      );
      expect(hook.result.current.turns).toHaveLength(1);
      expect(reconcileChat).not.toHaveBeenCalled();
    }
  );

  it("isolates throwing error and unauthorized callbacks from durable state changes", async () => {
    const terminal = renderOutbox({
      sendChat: vi.fn().mockRejectedValue(
        trustedError(409, "request_abandoned")
      ),
      onError: vi.fn(async () => {
        throw new Error("view error");
      })
    });
    act(() => terminal.result.current.enqueue({ message: "terminal" }));
    await waitFor(() =>
      expect(terminal.result.current.turns[0].status).toBe("failed")
    );

    disposeAllCompanionOutboxes({ clearStorage: true });
    const unauthorized = renderOutbox({
      sendChat: vi.fn().mockRejectedValue(new ApiError("unauthorized", 401)),
      onUnauthorized: vi.fn(async () => {
        throw new Error("view unauthorized");
      })
    });
    act(() => unauthorized.result.current.enqueue({ message: "clear me" }));
    await waitFor(() =>
      expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([])
    );
  });

  it("continues recreation and migration when rebuild callbacks throw", async () => {
    const nextConversationId = "conversation-2";
    const recreateConversation = vi.fn().mockResolvedValue(nextConversationId);
    const hook = renderOutbox({
      sendChat: vi.fn().mockRejectedValue(
        trustedError(404, "conversation_not_found")
      ),
      recreateConversation,
      onRebuildConversation: vi.fn(async () => {
        throw new Error("view rebuild");
      }),
      onScopeMigrated: vi.fn(async () => {
        throw new Error("view migrated");
      })
    });

    act(() => hook.result.current.enqueue({ message: "migrate me" }));

    await waitFor(() => expect(recreateConversation).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(getOutboxSnapshot(accountId, nextConversationId).turns).toHaveLength(1)
    );
    expect(getOutboxSnapshot(accountId, conversationId)).toEqual({
      turns: [],
      recoveryDrafts: []
    });
  });

  it("releases an idle unmounted controller from the registry", () => {
    const hook = renderOutbox();
    const controller = getCompanionOutboxController(accountId, conversationId);

    hook.unmount();

    expect(getCompanionOutboxController(accountId, conversationId)).not.toBe(
      controller
    );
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

  it("restarts backoff at two seconds after a failed head is retried with a new id", async () => {
    vi.useFakeTimers();
    const first = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "retry me",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, first.requestId, {
      status: "unknown"
    });
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "failed",
      failure_code: "request_abandoned"
    });
    const hook = renderOutbox({
      reconcileChat,
      sendChat: vi.fn().mockRejectedValue(new ApiError("offline", 0))
    });

    await act(async () => hook.result.current.reconcileNow());
    expect(hook.result.current.turns[0].status).toBe("failed");
    act(() => hook.result.current.retryFailed(first.requestId));
    expect(hook.result.current.error).toBeNull();
    await act(async () => Promise.resolve());
    expect(hook.result.current.turns[0].status).toBe("unknown");

    await act(async () => vi.advanceTimersByTimeAsync(1_999));
    expect(reconcileChat).toHaveBeenCalledTimes(1);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(reconcileChat).toHaveBeenCalledTimes(2);
  });

  it("restarts backoff at two seconds after abandoning a failed head", async () => {
    vi.useFakeTimers();
    const first = enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "abandon me",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    updateOutboxHead(accountId, conversationId, first.requestId, {
      status: "unknown"
    });
    enqueueOutboxTurn(accountId, conversationId, {
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "next head",
      createdAt: "2026-07-21T00:00:01.000Z"
    });
    const reconcileChat = vi.fn().mockResolvedValue({
      status: "failed",
      failure_code: "request_abandoned"
    });
    const hook = renderOutbox({
      reconcileChat,
      sendChat: vi.fn().mockRejectedValue(new ApiError("offline", 0))
    });

    await act(async () => hook.result.current.reconcileNow());
    expect(hook.result.current.turns[0].status).toBe("failed");
    act(() => hook.result.current.abandon(first.requestId));
    expect(hook.result.current.error).toBeNull();
    await act(async () => Promise.resolve());
    expect(hook.result.current.turns[0]).toMatchObject({
      message: "next head",
      status: "unknown"
    });

    await act(async () => vi.advanceTimersByTimeAsync(1_999));
    expect(reconcileChat).toHaveBeenCalledTimes(1);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(reconcileChat).toHaveBeenCalledTimes(2);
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

  it("atomically requeues confirmed conflict drafts through the hook", async () => {
    const pending = deferred<CompanionChatResponse>();
    enqueueOutboxTurn(accountId, conversationId, {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "first recovered body",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    enqueueOutboxTurn(accountId, conversationId, {
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "second recovered body",
      createdAt: "2026-07-21T00:00:01.000Z"
    });
    recoverUnsafeOutbox(accountId, conversationId, "request_id_conflict");
    const hook = renderOutbox({ sendChat: vi.fn().mockReturnValue(pending.promise) });

    act(() => hook.result.current.recoverDrafts());

    expect(hook.result.current.recoveryDrafts).toEqual([]);
    expect(hook.result.current.turns.map((turn) => turn.message)).toEqual([
      "first recovered body",
      "second recovered body"
    ]);
    expect(new Set(hook.result.current.turns.map((turn) => turn.requestId)).size).toBe(2);
  });

  it("recreates a missing conversation and migrates ordered drafts to new ids in a new scope", async () => {
    const nextConversationId = "conversation-2";
    const recreateConversation = vi.fn().mockResolvedValue(nextConversationId);
    const onScopeMigrated = vi.fn();
    const initialSend = vi
      .fn()
      .mockRejectedValue(trustedError(404, "conversation_not_found"));
    const hook = renderOutbox({
      sendChat: initialSend,
      recreateConversation,
      onScopeMigrated
    });
    let oldIds: string[] = [];
    act(() => {
      oldIds = [
        hook.result.current.enqueue({
          message: "first body",
          supportMode: "comfort",
          followUpMemoryId: followUpId
        }).requestId,
        hook.result.current.enqueue({
          message: "second body",
          supportMode: "problem_solve"
        }).requestId
      ];
    });

    await waitFor(() =>
      expect(onScopeMigrated).toHaveBeenCalledWith({
        accountId,
        previousConversationId: conversationId,
        conversationId: nextConversationId
      })
    );
    expect(recreateConversation).toHaveBeenCalledTimes(1);
    expect(getOutboxSnapshot(accountId, conversationId)).toEqual({
      turns: [],
      recoveryDrafts: []
    });
    const migrated = getOutboxSnapshot(accountId, nextConversationId).turns;
    expect(migrated.map(({ message, supportMode, followUpMemoryId, status }) => ({
      message,
      supportMode,
      followUpMemoryId,
      status
    }))).toEqual([
      {
        message: "first body",
        supportMode: "comfort",
        followUpMemoryId: followUpId,
        status: "queued"
      },
      {
        message: "second body",
        supportMode: "problem_solve",
        followUpMemoryId: undefined,
        status: "queued"
      }
    ]);
    expect(migrated.map((turn) => turn.requestId)).not.toEqual(oldIds);

    const migratedSend = vi.fn(async (payload) => resultFor(payload));
    renderHook(() =>
      useCompanionOutbox({
        accountId,
        conversationId: nextConversationId,
        companionName: "Yunqiao",
        sendChat: migratedSend,
        reconcileChat: vi.fn()
      })
    );
    await waitFor(() => expect(migratedSend).toHaveBeenCalledTimes(2));
    expect(migratedSend.mock.calls.map(([payload]) => payload.request_id)).toEqual(
      migrated.map((turn) => turn.requestId)
    );
    expect(
      migratedSend.mock.calls.some(([payload]) => oldIds.includes(payload.request_id))
    ).toBe(false);
  });

  it("notifies the current subscriber when recreation finishes after a same-scope takeover", async () => {
    const nextConversationId = "conversation-2";
    const pendingRecreation = deferred<string>();
    const sendChat = vi
      .fn()
      .mockRejectedValue(trustedError(404, "conversation_not_found"));
    const recreateConversation = vi
      .fn()
      .mockReturnValue(pendingRecreation.promise);
    const oldOnScopeMigrated = vi.fn();
    const first = renderOutbox({
      sendChat,
      recreateConversation,
      onScopeMigrated: oldOnScopeMigrated
    });
    let oldIds: string[] = [];
    act(() => {
      oldIds = [
        first.result.current.enqueue({ message: "first body" }).requestId,
        first.result.current.enqueue({ message: "second body" }).requestId
      ];
    });
    await waitFor(() => expect(recreateConversation).toHaveBeenCalledTimes(1));

    first.unmount();
    const currentOnScopeMigrated = vi.fn();
    renderOutbox({
      sendChat,
      recreateConversation,
      onScopeMigrated: currentOnScopeMigrated
    });
    expect(sendChat).toHaveBeenCalledTimes(1);
    expect(recreateConversation).toHaveBeenCalledTimes(1);

    await act(async () => {
      pendingRecreation.resolve(nextConversationId);
      await pendingRecreation.promise;
    });

    await waitFor(() => expect(currentOnScopeMigrated).toHaveBeenCalledTimes(1));
    expect(currentOnScopeMigrated).toHaveBeenCalledWith({
      accountId,
      previousConversationId: conversationId,
      conversationId: nextConversationId
    });
    expect(oldOnScopeMigrated).not.toHaveBeenCalled();
    expect(sendChat).toHaveBeenCalledTimes(1);
    expect(recreateConversation).toHaveBeenCalledTimes(1);
    expect(getOutboxSnapshot(accountId, conversationId)).toEqual({
      turns: [],
      recoveryDrafts: []
    });
    const migrated = getOutboxSnapshot(accountId, nextConversationId).turns;
    expect(migrated.map(({ message, status }) => ({ message, status }))).toEqual([
      { message: "first body", status: "queued" },
      { message: "second body", status: "queued" }
    ]);
    expect(
      migrated.some((turn) => oldIds.includes(turn.requestId))
    ).toBe(false);
  });

  it("ignores a late conversation recreation after its scope is disposed", async () => {
    const pendingRecreation = deferred<string>();
    const onScopeMigrated = vi.fn();
    const hook = renderOutbox({
      sendChat: vi
        .fn()
        .mockRejectedValue(trustedError(404, "conversation_not_found")),
      recreateConversation: vi.fn().mockReturnValue(pendingRecreation.promise),
      onScopeMigrated
    });
    act(() => hook.result.current.enqueue({ message: "keep as recovery" }));
    await waitFor(() =>
      expect(hook.result.current.recoveryDrafts).toHaveLength(1)
    );

    act(() => disposeCompanionOutboxScope(accountId, conversationId));
    await act(async () => {
      pendingRecreation.resolve("conversation-late");
      await pendingRecreation.promise;
      await Promise.resolve();
    });

    expect(getOutboxSnapshot(accountId, conversationId).recoveryDrafts).toHaveLength(1);
    expect(getOutboxSnapshot(accountId, "conversation-late")).toEqual({
      turns: [],
      recoveryDrafts: []
    });
    expect(onScopeMigrated).not.toHaveBeenCalled();
  });

  it("stops repeated unavailable outcomes after a not_found reconciliation", async () => {
    const conversationSend = vi
      .fn()
      .mockRejectedValue(trustedError(409, "conversation_unavailable"));
    const recreateConversation = vi.fn().mockResolvedValue("conversation-2");
    const conversationHook = renderOutbox({
      sendChat: conversationSend,
      reconcileChat: vi.fn().mockResolvedValue({ status: "not_found" }),
      recreateConversation
    });
    act(() => conversationHook.result.current.enqueue({ message: "rebuild once" }));
    await waitFor(() =>
      expect(conversationHook.result.current.turns[0].status).toBe("unknown")
    );
    await act(async () => conversationHook.result.current.reconcileNow());
    await waitFor(() => expect(recreateConversation).toHaveBeenCalledTimes(1));
    expect(conversationSend).toHaveBeenCalledTimes(2);

    disposeAllCompanionOutboxes({ clearStorage: true });
    const followUpSend = vi
      .fn()
      .mockRejectedValue(trustedError(409, "follow_up_unavailable"));
    const followUpHook = renderOutbox({
      sendChat: followUpSend,
      reconcileChat: vi.fn().mockResolvedValue({ status: "not_found" })
    });
    act(() => {
      followUpHook.result.current.enqueue({
        message: "confirm removal",
        followUpMemoryId: followUpId
      });
      followUpHook.result.current.enqueue({ message: "must stay queued" });
    });
    await waitFor(() =>
      expect(followUpHook.result.current.turns[0].status).toBe("unknown")
    );
    await act(async () => followUpHook.result.current.reconcileNow());

    expect(followUpHook.result.current.turns[0]).toMatchObject({
      message: "confirm removal",
      status: "failed"
    });
    expect(followUpHook.result.current.turns[0].followUpMemoryId).toBeUndefined();
    expect(followUpHook.result.current.error).toMatchObject({
      code: "follow_up_unavailable",
      action: "confirm_without_follow_up"
    });
    expect(followUpSend).toHaveBeenCalledTimes(2);
    expect(followUpHook.result.current.turns[1].message).toBe("must stay queued");
  });

  it("does not schedule restored turns while recovery drafts need acknowledgement", async () => {
    const key = `companion.outbox.${encodeURIComponent(accountId)}/${encodeURIComponent(conversationId)}`;
    sessionStorage.setItem(
      key,
      JSON.stringify({
        turns: [
          {
            accountId,
            conversationId,
            requestId: "11111111-1111-4111-8111-111111111111",
            message: "wait behind recovery",
            createdAt: "2026-07-21T00:00:00.000Z",
            status: "queued"
          }
        ],
        recoveryDrafts: [
          {
            reason: "request_id_conflict",
            message: "confirm me",
            createdAt: "2026-07-21T00:00:01.000Z"
          }
        ]
      })
    );
    loadProductChatOutbox(accountId, conversationId, true);
    const hook = renderOutbox();
    await act(async () => Promise.resolve());
    expect(hook.sendChat).not.toHaveBeenCalled();

    act(() => hook.result.current.acknowledgeRecovery(0));
    await waitFor(() => expect(hook.sendChat).toHaveBeenCalledTimes(1));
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

  it("uses public account switching to isolate a new scope from late old-account work", async () => {
    const oldPending = deferred<CompanionChatResponse>();
    const oldSend = vi.fn().mockReturnValue(oldPending.promise);
    const oldResult = vi.fn();
    authenticate(accountId);
    const oldHook = renderOutbox({ sendChat: oldSend, onResult: oldResult });
    act(() => {
      oldHook.result.current.enqueue({ message: "old in flight" });
      oldHook.result.current.enqueue({ message: "old queued" });
    });
    await waitFor(() => expect(oldSend).toHaveBeenCalledTimes(1));

    authenticate("account-2");
    const newSend = vi.fn(async (payload) => resultFor(payload));
    const newResult = vi.fn();
    const newHook = renderHook(() =>
      useCompanionOutbox({
        accountId: "account-2",
        conversationId: "conversation-new",
        companionName: "Yunqiao",
        sendChat: newSend,
        reconcileChat: vi.fn(),
        onResult: newResult
      })
    );
    act(() => newHook.result.current.enqueue({ message: "new account" }));
    await waitFor(() => expect(newResult).toHaveBeenCalledTimes(1));

    const oldPayload = oldSend.mock.calls[0][0];
    oldPending.resolve(resultFor(oldPayload));
    await act(async () => Promise.resolve());

    expect(oldResult).not.toHaveBeenCalled();
    expect(oldSend).toHaveBeenCalledTimes(1);
    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([]);
    expect(newSend).toHaveBeenCalledTimes(1);
    expect(newResult.mock.calls[0][0].user_message.content).toBe("new account");
  });

  it("uses public logout and client 401 cleanup to cancel queued account work", async () => {
    const logoutPending = deferred<CompanionChatResponse>();
    authenticate(accountId);
    const logoutHook = renderOutbox({ sendChat: vi.fn().mockReturnValue(logoutPending.promise) });
    act(() => {
      logoutHook.result.current.enqueue({ message: "logout active" });
      logoutHook.result.current.enqueue({ message: "logout queued" });
    });
    await waitFor(() => expect(logoutHook.result.current.turns[0].status).toBe("sending"));
    clearAuth();
    expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([]);

    authenticate(accountId);
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Authentication required." }), {
        status: 401,
        headers: { "Content-Type": "application/json" }
      })
    );
    vi.stubGlobal("fetch", fetchMock);
    const unauthorizedResult = vi.fn();
    const unauthorizedHook = renderOutbox({
      sendChat: (payload: CompanionChatRequest) =>
        apiRequest<CompanionChatResponse>("/api/v1/chat", {
          method: "POST",
          body: JSON.stringify(payload)
        }),
      onResult: unauthorizedResult
    });
    act(() => {
      unauthorizedHook.result.current.enqueue({ message: "401 active" });
      unauthorizedHook.result.current.enqueue({ message: "401 queued" });
    });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(getOutboxSnapshot(accountId, conversationId).turns).toEqual([])
    );
    expect(unauthorizedResult).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it.each([
    [403, "onboarding_required", "complete_onboarding"],
    [409, "request_abandoned", "retry"]
  ])("classifies trusted %s %s as a terminal failed head", async (status, detail, action) => {
    const sendChat = vi.fn().mockRejectedValue(trustedError(status, detail));
    const hook = renderOutbox({
      sendChat
    });
    act(() => {
      hook.result.current.enqueue({ message: "terminal head" });
      hook.result.current.enqueue({ message: "do not dispatch" });
    });

    await waitFor(() => expect(hook.result.current.turns[0].status).toBe("failed"));
    expect(hook.result.current.error).toMatchObject({ code: detail, action });
    expect(sendChat).toHaveBeenCalledTimes(1);
  });
});
