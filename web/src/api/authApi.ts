import { apiRequest } from "./client";
import type { AuthCredentials, User } from "../types";

export function getCurrentUser(): Promise<User> {
  return apiRequest<User>("/api/v1/auth/me");
}
export function register(credentials: AuthCredentials): Promise<User> {
  return apiRequest<User>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function login(credentials: AuthCredentials): Promise<User> {
  return apiRequest<User>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/api/v1/auth/logout", { method: "POST" });
}
