import { StrictMode, useLayoutEffect } from "react";
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  vi.resetModules();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([
  { preference: "dark", systemDark: false },
  { preference: "system", systemDark: true },
])(
  "uses stored $preference on the first committed render",
  async ({ preference, systemDark }) => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({
        matches: systemDark,
        media: "(prefers-color-scheme: dark)",
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    );
    localStorage.setItem("companion-theme", preference);
    document.documentElement.dataset.theme = "dark";
    const [{ ThemeProvider }, { ThemeControl }, { useThemeState }] = await Promise.all([
      import("./ThemeProvider"),
      import("./ThemeControl"),
      import("../stores/themeStore"),
    ]);
    const commits: string[] = [];

    function FirstCommitProbe() {
      const { resolved } = useThemeState();
      useLayoutEffect(() => {
        commits.push(resolved);
      }, [resolved]);
      return <output>{resolved}</output>;
    }

    const view = render(
      <ThemeProvider>
        <ThemeControl />
        <FirstCommitProbe />
      </ThemeProvider>,
    );

    const selectedTheme = view.getByRole("radio", { checked: true });
    expect(selectedTheme).toHaveAttribute("value", preference);
    expect(selectedTheme).toBeChecked();
    expect(view.getByText("dark")).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(commits).not.toContain("light");
    view.unmount();
  },
);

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
