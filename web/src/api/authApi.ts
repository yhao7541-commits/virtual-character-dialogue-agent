import type {
  AuthResponse,
  AuthUser,
  LoginRequest,
  OnboardingRequest,
  RegisterRequest
} from "../types";
import { apiRequest } from "./client";
import { COMPANION_NAME } from "./companionApi";

export function register(payload: RegisterRequest): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function login(payload: LoginRequest): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/api/v1/auth/logout", {
    method: "POST"
  });
}

export function getMe(): Promise<AuthUser> {
  return apiRequest<AuthUser>("/api/v1/me");
}

export function completeOnboarding(
  payload: OnboardingRequest | Omit<OnboardingRequest, "companion_name">
): Promise<AuthUser> {
  return apiRequest<AuthUser>("/api/v1/onboarding", {
    method: "POST",
    body: JSON.stringify({
      ...payload,
      companion_name:
        "companion_name" in payload ? payload.companion_name : COMPANION_NAME
    })
  });
}
