import { afterEach, describe, expect, it, vi } from "vitest";

import type { CompanionChatRequest } from "../types";
import { reconcileCompanionChat } from "./companionApi";

describe("reconcileCompanionChat", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("encodes the request id in the path and preserves the request body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "not_found" }), {
        status: 200,
        headers: { "Content-Type": "application/json" }
      })
    );
    vi.stubGlobal("fetch", fetchMock);
    const payload: CompanionChatRequest = {
      conversation_id: "conversation-1",
      request_id: "request/id",
      message: "hello"
    };

    await reconcileCompanionChat(payload.request_id, payload);

    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe("/api/v1/chat-requests/request%2Fid/reconcile");
    expect(JSON.parse(String(init.body))).toEqual(payload);
  });
});
