import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import LoginPage from "./LoginPage";
import RegisterPage from "./RegisterPage";

vi.mock("../api/authApi", () => ({ login: vi.fn(), register: vi.fn() }));
vi.mock("../stores/authStore", () => ({ setAuth: vi.fn() }));

afterEach(cleanup);

it("separates the Starry Night atmosphere from the standard login form", () => {
  render(<LoginPage onShowRegister={vi.fn()} />);

  expect(screen.getByRole("region", { name: "星夜低语" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "登录" })).toBeInTheDocument();
  expect(screen.getByLabelText("邮箱")).toHaveAttribute("autocomplete", "email");
  expect(screen.getByLabelText("密码")).toHaveAttribute("autocomplete", "current-password");
});

it("keeps the adult and policy controls in the registration form", () => {
  render(<RegisterPage onShowLogin={vi.fn()} />);

  expect(screen.getByRole("region", { name: "创建账户" })).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "我已年满18周岁" })).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "我同意服务条款和隐私政策" })).toBeInTheDocument();
});
