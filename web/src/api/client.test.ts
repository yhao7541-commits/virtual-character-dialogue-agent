import { afterEach, describe, expect, it, vi } from "vitest";

import {
  enqueueOutboxTurn,
  getOutboxSnapshot
} from "../stores/productChatOutbox";
import {
  clearAuth,
  getAccessToken,
  setAuth
} from "../stores/authStore";
import { ApiError, apiRequest } from "./client";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function authenticate(id: string): void {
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

describe("ApiError response metadata", () => {
  afterEach(() => {
    clearAuth();
    vi.unstubAllGlobals();
  });

  it("marks a same-origin JSON string detail as trusted", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "request_in_progress" }), {
          status: 409,
          headers: { "Content-Type": "application/json" }
        })
      )
    );

    const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      detail: "request_in_progress",
      response: { trustedJson: true, detailKind: "string" }
    });
  });

  it("rejects a successful response from a different final URL", async () => {
    const response = new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" }
    });
    Object.defineProperty(response, "url", {
      value: `${window.location.origin}/api/v1/redirected`
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 200,
      response: { trustedJson: false, detailKind: "invalid" }
    });
  });

  it("rejects a successful response without a final URL", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" }
        })
      )
    );

    await expect(apiRequest("/api/v1/chat")).rejects.toBeInstanceOf(ApiError);
  });

  it.each([
    ["text/html", "<html>ok</html>"],
    ["application/json", "{broken"]
  ])("rejects a successful %s response that is not trusted JSON", async (contentType, body) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(body, {
          status: 200,
          headers: { "Content-Type": contentType }
        })
      )
    );

    const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 200,
      response: { trustedJson: false, detailKind: "invalid" }
    });
  });

  it("does not trust HTML or invalid JSON even when the status is meaningful", async () => {
    for (const response of [
      new Response("<html>request_in_progress</html>", {
        status: 409,
        headers: { "Content-Type": "text/html" }
      }),
      new Response("{broken", {
        status: 409,
        headers: { "Content-Type": "application/json" }
      })
    ]) {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
      const error = await apiRequest("/api/v1/chat").catch((caught) => caught);
      expect(error).toMatchObject({
        detail: null,
        response: { trustedJson: false, detailKind: "invalid" }
      });
    }
  });

  it("recognizes the FastAPI validation detail array without flattening it into a string", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [
              {
                type: "string_too_long",
                loc: ["body", "message"],
                msg: "String should have at most 4000 characters",
                input: "x"
              }
            ]
          }),
          { status: 422, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(error).toMatchObject({
      status: 422,
      detail: null,
      response: { trustedJson: true, detailKind: "validation" }
    });
  });

  it("does not trust JSON after a cross-origin redirect", async () => {
    const response = new Response(
      JSON.stringify({ detail: "request_id_conflict" }),
      { status: 409, headers: { "Content-Type": "application/json" } }
    );
    Object.defineProperty(response, "url", {
      value: "https://untrusted.example/api/v1/chat"
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(error).toMatchObject({
      detail: "request_id_conflict",
      response: { trustedJson: false, detailKind: "string" }
    });
  });

  it("does not trust a same-origin redirect to a different path or query", async () => {
    for (const responseUrl of [
      `${window.location.origin}/api/v1/other`,
      `${window.location.origin}/api/v1/chat?redirected=true`
    ]) {
      const response = new Response(
        JSON.stringify({ detail: "request_id_conflict" }),
        { status: 409, headers: { "Content-Type": "application/json" } }
      );
      Object.defineProperty(response, "url", { value: responseUrl });
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

      const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

      expect(error).toMatchObject({
        response: { trustedJson: false, detailKind: "string" }
      });
    }
  });

  it("requires application errors to be exactly a JSON detail string", async () => {
    for (const [body, contentType] of [
      [{ detail: "request_abandoned", extra: true }, "application/json"],
      [{ detail: "request_abandoned" }, "application/problem+json"]
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(
          new Response(JSON.stringify(body), {
            status: 409,
            headers: { "Content-Type": contentType }
          })
        )
      );

      const error = await apiRequest("/api/v1/chat").catch((caught) => caught);

      expect(error).toMatchObject({
        detail: null,
        response: { trustedJson: false, detailKind: "invalid" }
      });
    }
  });

  it("accepts only the strict FastAPI 422 validation schema", async () => {
    const valid = new Response(
      JSON.stringify({
        detail: [
          {
            type: "string_too_long",
            loc: ["body", "message"],
            msg: "String should have at most 4000 characters",
            input: "x"
          }
        ]
      }),
      { status: 422, headers: { "Content-Type": "application/json" } }
    );
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(valid));
    await expect(apiRequest("/api/v1/chat").catch((caught) => caught)).resolves.toMatchObject({
      response: { trustedJson: true, detailKind: "validation" }
    });

    for (const [status, body] of [
      [409, { detail: [{ type: "value_error", loc: ["body"], msg: "bad" }] }],
      [422, { detail: [{ type: "value_error", loc: ["body"], msg: "bad", surprise: true }] }],
      [422, { detail: [{ type: "value_error", loc: ["body"], msg: "bad" }], extra: true }]
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(
          new Response(JSON.stringify(body), {
            status,
            headers: { "Content-Type": "application/json" }
          })
        )
      );

      const error = await apiRequest("/api/v1/chat").catch((caught) => caught);
      expect(error).toMatchObject({
        detail: null,
        response: { trustedJson: false, detailKind: "invalid" }
      });
    }
  });

  it("does not let a late 401 from an old token clear the new account", async () => {
    const pending = deferred<Response>();
    const fetchMock = vi.fn().mockReturnValue(pending.promise);
    authenticate("old-account");
    vi.stubGlobal("fetch", fetchMock);

    const request = apiRequest("/api/v1/chat").catch((caught) => caught);
    expect(fetchMock.mock.calls[0][1].headers.get("Authorization")).toBe(
      "Bearer token-old-account"
    );

    authenticate("new-account");
    enqueueOutboxTurn("new-account", "new-conversation", {
      requestId: "11111111-1111-4111-8111-111111111111",
      message: "keep new work",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    pending.resolve(
      new Response(JSON.stringify({ detail: "Authentication required." }), {
        status: 401,
        headers: { "Content-Type": "application/json" }
      })
    );

    await request;

    expect(getAccessToken()).toBe("token-new-account");
    expect(
      getOutboxSnapshot("new-account", "new-conversation").turns
    ).toHaveLength(1);
  });

  it("does not let a late 401 from an unauthenticated request clear a later login", async () => {
    const pending = deferred<Response>();
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(pending.promise));

    const request = apiRequest("/api/v1/public").catch((caught) => caught);
    authenticate("new-account");
    enqueueOutboxTurn("new-account", "new-conversation", {
      requestId: "22222222-2222-4222-8222-222222222222",
      message: "keep post-login work",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    pending.resolve(
      new Response(JSON.stringify({ detail: "Authentication required." }), {
        status: 401,
        headers: { "Content-Type": "application/json" }
      })
    );

    await request;

    expect(getAccessToken()).toBe("token-new-account");
    expect(
      getOutboxSnapshot("new-account", "new-conversation").turns
    ).toHaveLength(1);
  });

  it("clears auth and outbox when the current token receives a 401", async () => {
    authenticate("current-account");
    enqueueOutboxTurn("current-account", "current-conversation", {
      requestId: "33333333-3333-4333-8333-333333333333",
      message: "clear current work",
      createdAt: "2026-07-21T00:00:00.000Z"
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Authentication required." }), {
          status: 401,
          headers: { "Content-Type": "application/json" }
        })
      )
    );

    await apiRequest("/api/v1/chat").catch((caught) => caught);

    expect(getAccessToken()).toBeNull();
    expect(
      getOutboxSnapshot("current-account", "current-conversation").turns
    ).toEqual([]);
  });
});
