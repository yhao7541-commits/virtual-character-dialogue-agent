import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

export interface ThemeState {
  preference: ThemePreference;
  resolved: ResolvedTheme;
}

export const THEME_STORAGE_KEY = "companion-theme";

const SYSTEM_QUERY = "(prefers-color-scheme: dark)";
const preferences = new Set<ThemePreference>(["system", "light", "dark"]);
const subscribers = new Set<() => void>();

let state: ThemeState = { preference: "system", resolved: "light" };
let mediaQuery: MediaQueryList | null = null;
let mediaListening = false;
let runtimeUsers = 0;

function getMediaQuery() {
  if (!mediaQuery && typeof window !== "undefined" && window.matchMedia) {
    mediaQuery = window.matchMedia(SYSTEM_QUERY);
  }
  return mediaQuery;
}

function readPreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY) as ThemePreference | null;
    return stored && preferences.has(stored) ? stored : "system";
  } catch {
    return "system";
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

  const preference = readPreference();
  publish({ preference, resolved: resolveTheme(preference) });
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
