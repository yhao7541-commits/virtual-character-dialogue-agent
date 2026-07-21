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
});
