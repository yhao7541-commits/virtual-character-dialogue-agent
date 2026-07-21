import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

export interface ThemeState {
  preference: ThemePreference;
  resolved: ResolvedTheme;
}

export const THEME_STORAGE_KEY = "companion-theme";

const SYSTEM_QUERY = "(prefers-color-scheme: dark)";
const preferences: readonly ThemePreference[] = ["system", "light", "dark"];
const subscribers = new Set<() => void>();

let mediaQuery: MediaQueryList | null = null;
let mediaListening = false;
let runtimeUsers = 0;

function getMediaQuery() {
  try {
    if (!mediaQuery && typeof window !== "undefined" && window.matchMedia) {
      mediaQuery = window.matchMedia(SYSTEM_QUERY);
    }
  } catch {
    return null;
  }
  return mediaQuery;
}

function readBrowserTheme(): ThemeState {
  if (typeof window === "undefined") {
    return { preference: "system", resolved: "light" };
  }

  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    const preference = preferences.includes(stored as ThemePreference)
      ? (stored as ThemePreference)
      : "system";
    return { preference, resolved: resolveTheme(preference) };
  } catch {
    return { preference: "system", resolved: "light" };
  }
}

function resolveTheme(preference: ThemePreference): ResolvedTheme {
  if (preference !== "system") return preference;
  return getMediaQuery()?.matches ? "dark" : "light";
}

function applyTheme(theme: ResolvedTheme) {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.theme = theme;
  }
}

let state: ThemeState = readBrowserTheme();
applyTheme(state.resolved);

function publish(next: ThemeState) {
  if (next.preference === state.preference && next.resolved === state.resolved) return;
  state = next;
  applyTheme(next.resolved);
  subscribers.forEach((subscriber) => subscriber());
}

function handleSystemChange(event: MediaQueryListEvent) {
  if (state.preference === "system") {
    publish({ preference: "system", resolved: event.matches ? "dark" : "light" });
  }
}

function syncSystemListener() {
  const query = getMediaQuery();
  const shouldListen = runtimeUsers > 0 && state.preference === "system";
  if (query && shouldListen && !mediaListening) {
    query.addEventListener("change", handleSystemChange);
    mediaListening = true;
  } else if (query && !shouldListen && mediaListening) {
    query.removeEventListener("change", handleSystemChange);
    mediaListening = false;
  }
}

export function getThemeState() {
  return state;
}

export function subscribeTheme(subscriber: () => void) {
  subscribers.add(subscriber);
  return () => subscribers.delete(subscriber);
}

export function useThemeState() {
  return useSyncExternalStore(subscribeTheme, getThemeState, getThemeState);
}

export function startThemeRuntime() {
  runtimeUsers += 1;
  if (runtimeUsers > 1) return;

  publish(readBrowserTheme());
  applyTheme(state.resolved);
  syncSystemListener();
}

export function stopThemeRuntime() {
  runtimeUsers = Math.max(0, runtimeUsers - 1);
  syncSystemListener();
}

export function setThemePreference(preference: ThemePreference) {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, preference);
  } catch {
    // The selected theme still applies when storage is unavailable.
  }
  publish({ preference, resolved: resolveTheme(preference) });
  applyTheme(state.resolved);
  syncSystemListener();
}
