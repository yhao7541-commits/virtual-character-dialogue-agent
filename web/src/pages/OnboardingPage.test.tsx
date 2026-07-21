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

  it("previews the normalized name while the user is typing", async () => {
    const user = userEvent.setup();
    render(<OnboardingPage />);

    await user.type(
      screen.getByLabelText("给你的陪伴者起个名字"),
      "  Ｌｕｎａ１２  "
    );

    expect(screen.getByText("Luna12")).toBeInTheDocument();
    expect(screen.getByText(/会这样陪你说话/)).toBeInTheDocument();
  });

  it("keeps the typed name and marks the field when validation fails", async () => {
    const user = userEvent.setup();
    render(<OnboardingPage />);
    const input = screen.getByLabelText("给你的陪伴者起个名字");
    const longName = "星".repeat(21);

    await user.type(input, longName);
    await user.click(screen.getByRole("radio", { name: /安静倾听/ }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "保存并进入" }));

    expect(input).toHaveValue(longName);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("角色名字不能超过 20 个字符")).toBeInTheDocument();
  });

  it("clears stale name validation as soon as the input changes", async () => {
    const user = userEvent.setup();
    render(<OnboardingPage />);
    const input = screen.getByLabelText("给你的陪伴者起个名字");

    await user.click(screen.getByRole("radio", { name: /安静倾听/ }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "保存并进入" }));
    expect(screen.getByText("请输入角色名字")).toBeInTheDocument();

    await user.type(input, "晚");

    expect(screen.queryByText("请输入角色名字")).not.toBeInTheDocument();
    expect(input).not.toHaveAttribute("aria-invalid");
  });
});
