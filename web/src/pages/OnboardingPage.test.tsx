import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import OnboardingPage from "./OnboardingPage";

const { completeOnboardingMock, setAuthUserMock } = vi.hoisted(() => ({
  completeOnboardingMock: vi.fn(),
  setAuthUserMock: vi.fn()
}));

vi.mock("../api/authApi", () => ({
  completeOnboarding: completeOnboardingMock
}));

vi.mock("../stores/authStore", () => ({
  setAuthUser: setAuthUserMock
}));

describe("OnboardingPage companion name", () => {
  afterEach(cleanup);

  beforeEach(() => {
    completeOnboardingMock.mockReset();
    setAuthUserMock.mockReset();
    completeOnboardingMock.mockResolvedValue({
      id: "user-1",
      email: "user@example.com",
      companion_name: "Luna12",
      support_preference: "comfort",
      onboarding_complete: true
    });
  });

  it("normalizes the required companion name in the onboarding payload", async () => {
    const user = userEvent.setup();
    render(<OnboardingPage />);

    await user.type(screen.getByLabelText("给你的陪伴者起个名字"), "  Ｌｕｎａ１２  ");
    await user.click(screen.getByRole("radio", { name: /温和安慰/ }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "保存并进入" }));

    expect(completeOnboardingMock).toHaveBeenCalledWith({
      companion_name: "Luna12",
      support_preference: "comfort",
      ai_disclosure_acknowledged: true
    });
  });

  it("shows the shared validation error and does not submit a blank name", async () => {
    const user = userEvent.setup();
    render(<OnboardingPage />);

    await user.click(screen.getByRole("radio", { name: /安静倾听/ }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "保存并进入" }));

    expect(screen.getByText("请输入角色名字")).toBeInTheDocument();
    expect(completeOnboardingMock).not.toHaveBeenCalled();
  });
});
