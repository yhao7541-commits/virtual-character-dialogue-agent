import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

function installMatchMedia(initialDark = false) {
  let matches = initialDark;
  const listeners = new Set<EventListenerOrEventListenerObject>();
  const media = {
    get matches() {
      return matches;
    },
    media: "(prefers-color-scheme: dark)",
    onchange: null,
    addEventListener: vi.fn((_type: string, listener: EventListenerOrEventListenerObject) => {
      listeners.add(listener);
    }),
    removeEventListener: vi.fn((_type: string, listener: EventListenerOrEventListenerObject) => {
      listeners.delete(listener);
    }),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  } as unknown as MediaQueryList;

  const matchMedia = vi.fn(() => media);
  vi.stubGlobal("matchMedia", matchMedia);

  return {
    matchMedia,
    media,
    listeners,
    change(nextDark: boolean) {
      matches = nextDark;
      const event = { matches: nextDark, media: media.media } as MediaQueryListEvent;
      listeners.forEach((listener) => {
        if (typeof listener === "function") listener(event);
        else listener.handleEvent(event);
      });
    },
  };
}

describe("theme store", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
    vi.resetModules();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("bootstraps the first snapshot from an explicit stored preference", async () => {
    const system = installMatchMedia(false);
    localStorage.setItem("companion-theme", "dark");

    const theme = await import("./themeStore");

    expect(theme.getThemeState()).toEqual({ preference: "dark", resolved: "dark" });
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(system.matchMedia).not.toHaveBeenCalled();
  });

  it("bootstraps the first snapshot from the live system preference", async () => {
    installMatchMedia(true);
    localStorage.setItem("companion-theme", "system");

    const theme = await import("./themeStore");

    expect(theme.getThemeState()).toEqual({ preference: "system", resolved: "dark" });
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });

  it("falls back to system light when storage access throws", async () => {
    const system = installMatchMedia(true);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("storage unavailable");
    });

    const theme = await import("./themeStore");

    expect(theme.getThemeState()).toEqual({ preference: "system", resolved: "light" });
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    expect(system.matchMedia).not.toHaveBeenCalled();
  });

  it("falls back to system light when the system query throws", async () => {
    localStorage.setItem("companion-theme", "midnight");
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => {
        throw new Error("media query unavailable");
      }),
    );

    const theme = await import("./themeStore");

    expect(theme.getThemeState()).toEqual({ preference: "system", resolved: "light" });
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
  });

  it("imports without browser globals using the server fallback", async () => {
    vi.stubGlobal("window", undefined);

    const theme = await import("./themeStore");

    expect(theme.getThemeState()).toEqual({ preference: "system", resolved: "light" });
  });

  it("defaults invalid stored values to the live system theme", async () => {
    const system = installMatchMedia(true);
    localStorage.setItem("companion-theme", "midnight");
    const theme = await import("./themeStore");

    theme.startThemeRuntime();

    expect(theme.getThemeState()).toEqual({
      preference: "system",
      resolved: "dark",
    });
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(system.listeners).toHaveLength(1);
    theme.stopThemeRuntime();
  });

  it("persists manual choices and ignores system changes until system is chosen", async () => {
    const system = installMatchMedia(false);
    const theme = await import("./themeStore");
    theme.startThemeRuntime();

    theme.setThemePreference("dark");
    system.change(true);

    expect(localStorage.getItem(theme.THEME_STORAGE_KEY)).toBe("dark");
    expect(theme.getThemeState()).toEqual({
      preference: "dark",
      resolved: "dark",
    });
    expect(system.listeners).toHaveLength(0);

    theme.setThemePreference("system");
    expect(system.listeners).toHaveLength(1);
    system.change(false);
    expect(theme.getThemeState().resolved).toBe("light");
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    theme.stopThemeRuntime();
  });

  it("shares one media listener across consumers and removes it after the last stop", async () => {
    const system = installMatchMedia(false);
    const theme = await import("./themeStore");

    theme.startThemeRuntime();
    theme.startThemeRuntime();
    expect(system.listeners).toHaveLength(1);

    theme.stopThemeRuntime();
    expect(system.listeners).toHaveLength(1);

    theme.stopThemeRuntime();
    expect(system.listeners).toHaveLength(0);
  });
});

describe("theme prepaint", () => {
  const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8");
  const script = html.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";

  it("reads only the allowlisted theme key and resolves invalid values through the system", () => {
    const getItem = vi.fn(() => "midnight");
    const dataset: Record<string, string> = {};
    const matchMedia = vi.fn(() => ({ matches: true }));

    new Function("localStorage", "matchMedia", "document", script)(
      { getItem },
      matchMedia,
      { documentElement: { dataset } },
    );

    expect(getItem).toHaveBeenCalledOnce();
    expect(getItem).toHaveBeenCalledWith("companion-theme");
    expect(matchMedia).toHaveBeenCalledWith("(prefers-color-scheme: dark)");
    expect(dataset.theme).toBe("dark");
  });

  it("runs before the React module and honors a valid explicit preference", () => {
    const dataset: Record<string, string> = {};
    const matchMedia = vi.fn(() => ({ matches: true }));

    new Function("localStorage", "matchMedia", "document", script)(
      { getItem: () => "light" },
      matchMedia,
      { documentElement: { dataset } },
    );

    expect(html.indexOf("<script>")).toBeLessThan(html.indexOf('type="module"'));
    expect(matchMedia).not.toHaveBeenCalled();
    expect(dataset.theme).toBe("light");
  });

  it("falls back to system light when browser preference APIs throw", () => {
    for (const localStorage of [
      { getItem: () => { throw new Error("storage unavailable"); } },
      { getItem: () => "system" },
    ]) {
      const dataset: Record<string, string> = {};
      const matchMedia = vi.fn(() => {
        throw new Error("media query unavailable");
      });

      expect(() =>
        new Function("localStorage", "matchMedia", "document", script)(
          localStorage,
          matchMedia,
          { documentElement: { dataset } },
        ),
      ).not.toThrow();
      expect(dataset.theme).toBe("light");
    }
  });
});
