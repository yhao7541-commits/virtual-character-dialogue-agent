import { StrictMode } from "react";
import { render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

beforeEach(() => {
  localStorage.clear();
  vi.resetModules();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("does not leak system listeners through StrictMode remounts", async () => {
  const listeners = new Set<EventListenerOrEventListenerObject>();
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      media: "(prefers-color-scheme: dark)",
      onchange: null,
      addEventListener: (_type: string, listener: EventListenerOrEventListenerObject) =>
        listeners.add(listener),
      removeEventListener: (_type: string, listener: EventListenerOrEventListenerObject) =>
        listeners.delete(listener),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  const { ThemeProvider } = await import("./ThemeProvider");

  const view = render(
    <StrictMode>
      <ThemeProvider>
        <span>内容</span>
      </ThemeProvider>
    </StrictMode>,
  );

  expect(listeners).toHaveLength(1);
  view.unmount();
  expect(listeners).toHaveLength(0);
});
