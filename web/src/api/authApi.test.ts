import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthUser } from "../types";
import { completeOnboarding } from "./authApi";

const USER: AuthUser = {
  id: "user-1",
  email: "user@example.com",
  companion_name: "晚星",
  support_preference: "comfort",
  onboarding_complete: true
};

describe("completeOnboarding", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends the caller-provided companion name unchanged", async () => {
    const response = new Response(JSON.stringify(USER), {
      status: 200,
      headers: { "Content-Type": "application/json" }
    });
    Object.defineProperty(response, "url", {
      value: `${window.location.origin}/api/v1/onboarding`
    });
    const fetchMock = vi.fn().mockResolvedValue(response);
    vi.stubGlobal("fetch", fetchMock);

    await completeOnboarding({
      companion_name: "晚星",
      support_preference: "comfort",
      ai_disclosure_acknowledged: true
    });

    expect(fetchMock).toHaveBeenCalledOnce();
    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe("/api/v1/onboarding");
    expect(JSON.parse(String(init.body))).toEqual({
      companion_name: "晚星",
      support_preference: "comfort",
      ai_disclosure_acknowledged: true
    });
  });

  it("requires companion_name in the TypeScript contract", () => {
    if (false) {
      // @ts-expect-error companion_name is required by OnboardingRequest.
      void completeOnboarding({
        support_preference: "listen",
        ai_disclosure_acknowledged: true
      });
    }

    expect(completeOnboarding).toBeTypeOf("function");
  });
});
