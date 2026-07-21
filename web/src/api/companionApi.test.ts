import { afterEach, describe, expect, it, vi } from "vitest";

import type { CompanionChatRequest, CompanionChatResponse } from "../types";
import { ApiError } from "./client";
import { reconcileCompanionChat, sendCompanionChat } from "./companionApi";

const payload: CompanionChatRequest = {
  conversation_id: "conversation-1",
  request_id: "11111111-1111-4111-8111-111111111111",
  message: "hello"
};

function resultFor(request: CompanionChatRequest): CompanionChatResponse {
  return {
    request_id: request.request_id,
    conversation_id: request.conversation_id,
    support_mode: "neutral",
    support_mode_source: "preference_fallback",
    user_message: {
      id: "user-message-1",
      conversation_id: request.conversation_id,
      role: "user",
      content: request.message,
      support_mode: null,
      risk_level: null,
      response_source: null,
      created_at: "2026-07-21T00:00:00.000Z"
    },
    assistant_message: {
      id: "assistant-message-1",
      conversation_id: request.conversation_id,
      role: "assistant",
      content: "reply",
      support_mode: null,
      risk_level: null,
      response_source: "model",
      created_at: "2026-07-21T00:00:01.000Z"
    },
    memory_proposals: []
  };
}

function jsonResponse(body: unknown, path = "/api/v1/chat"): Response {
  const response = new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" }
  });
  Object.defineProperty(response, "url", {
    value: `${window.location.origin}${path}`
  });
  return response;
}

const reconciliationPath =
  `/api/v1/chat-requests/${encodeURIComponent(payload.request_id)}/reconcile`;

describe("reconcileCompanionChat", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("encodes the request id in the path and preserves the request body", async () => {
    const requestPath = "/api/v1/chat-requests/request%2Fid/reconcile";
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ status: "not_found" }, requestPath)
    );
    vi.stubGlobal("fetch", fetchMock);
    const request: CompanionChatRequest = {
      conversation_id: "conversation-1",
      request_id: "request/id",
      message: "hello"
    };

    await reconcileCompanionChat(request.request_id, request);

    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe(requestPath);
    expect(JSON.parse(String(init.body))).toEqual(request);
  });

  it("accepts a chat result only when its ids and nested structures match the request", async () => {
    const result = resultFor(payload);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(result)));

    await expect(sendCompanionChat(payload)).resolves.toEqual(result);
  });

  it.each([
    ["wrong request id", { ...resultFor(payload), request_id: "other-request" }],
    ["wrong conversation id", { ...resultFor(payload), conversation_id: "other-conversation" }],
    ["invalid user message", { ...resultFor(payload), user_message: { role: "user" } }],
    ["invalid assistant message", { ...resultFor(payload), assistant_message: { role: "assistant" } }],
    ["invalid proposals", { ...resultFor(payload), memory_proposals: [{}] }]
  ])("rejects a 200 chat response with %s", async (_label, body) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(body)));

    await expect(sendCompanionChat(payload)).rejects.toMatchObject({
      status: 200,
      response: { trustedJson: false, detailKind: "invalid" }
    } satisfies Partial<ApiError>);
  });

  it.each([
    { status: "not_found" },
    { status: "in_progress", retry_after_seconds: 3 },
    { status: "failed", failure_code: "request_abandoned" },
    { status: "succeeded", result: resultFor(payload) }
  ])("accepts the strict $status reconciliation state", async (body) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(body, reconciliationPath))
    );

    await expect(
      reconcileCompanionChat(payload.request_id, payload)
    ).resolves.toEqual(body);
  });

  it.each([
    { status: "not_found", extra: true },
    { status: "in_progress", retry_after_seconds: 0 },
    { status: "in_progress", retry_after_seconds: 3, extra: true },
    { status: "failed", failure_code: "" },
    { status: "failed", failure_code: "request_abandoned", extra: true },
    {
      status: "succeeded",
      result: { ...resultFor(payload), request_id: "wrong-request" }
    },
    { status: "mystery" }
  ])("rejects a malformed reconciliation payload %#", async (body) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(body, reconciliationPath))
    );

    await expect(
      reconcileCompanionChat(payload.request_id, payload)
    ).rejects.toBeInstanceOf(ApiError);
  });

  it("rejects reconciliation when the path and request body ids differ", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      reconcileCompanionChat("different-request", payload)
    ).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
