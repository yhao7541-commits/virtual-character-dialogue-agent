import { useSyncExternalStore } from "react";

import type { AuthResponse, AuthUser } from "../types";
import { clearAllProductChatState } from "./productChatStore";

type AuthState = {
  token: string | null;
  user: AuthUser | null;
};

type AuthListener = () => void;

const TOKEN_KEY = "companion.access_token";
const USER_KEY = "companion.user";
const listeners = new Set<AuthListener>();

let state = readStoredAuth();

export function getAccessToken(): string | null {
  return state.token;
}

export function setAuth(auth: AuthResponse): void {
  if (state.user?.id && state.user.id !== auth.user.id) {
    clearAllProductChatState();
  }
  state = {
    token: auth.access_token,
    user: auth.user
  };
  sessionStorage.setItem(TOKEN_KEY, auth.access_token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(auth.user));
  emitChange();
}

export function setAuthUser(user: AuthUser): void {
  if (state.user?.id && state.user.id !== user.id) {
    clearAllProductChatState();
  }
  state = { ...state, user };
  sessionStorage.setItem(USER_KEY, JSON.stringify(user));
  emitChange();
}

export function clearAuth(): void {
  clearAllProductChatState();
  state = { token: null, user: null };
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  emitChange();
}

export function useAuthState(): AuthState {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

function readStoredAuth(): AuthState {
  const token = sessionStorage.getItem(TOKEN_KEY);
  const serializedUser = sessionStorage.getItem(USER_KEY);
  if (!token || !serializedUser) {
    return { token: null, user: null };
  }

  try {
    return {
      token,
      user: JSON.parse(serializedUser) as AuthUser
    };
  } catch {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
    return { token: null, user: null };
  }
}

function subscribe(listener: AuthListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): AuthState {
  return state;
}

function getServerSnapshot(): AuthState {
  return state;
}

function emitChange(): void {
  listeners.forEach((listener) => listener());
}
