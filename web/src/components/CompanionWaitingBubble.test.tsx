import { act, cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";

import { CompanionWaitingBubble } from "./CompanionWaitingBubble";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("announces the response once while rotating only visual copy", () => {
  vi.useFakeTimers();
  render(<CompanionWaitingBubble companionName="晚星" />);

  expect(screen.getAllByText("AI 正在回应")).toHaveLength(1);
  expect(screen.getByText("晚星在认真听")).toHaveAttribute("aria-hidden", "true");

  act(() => vi.advanceTimersByTime(4200));

  expect(screen.getAllByText("AI 正在回应")).toHaveLength(1);
  expect(screen.getByText("慢慢说，我在这里")).toHaveAttribute("aria-hidden", "true");
});

it("stops the waiting breath for reduced-motion users", () => {
  const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
  const reducedMotion = css.slice(css.lastIndexOf("@media (prefers-reduced-motion: reduce)"));

  expect(reducedMotion).toContain(".companion-waiting-bubble__copy");
  expect(reducedMotion).toContain(".companion-waiting-bubble__pulse");
  expect(reducedMotion).toContain("animation: none !important");
});
