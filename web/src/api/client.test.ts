import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest } from "./client";

describe("ApiError response metadata", () => {
  afterEach(() => vi.unstubAllGlobals());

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
});
