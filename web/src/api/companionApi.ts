import type {
  AuthUser,
  ChatReconciliation,
  CompanionChatRequest,
  CompanionChatResponse,
  CompanionProfileRequest,
  Conversation,
  Memory,
  MemoryPage,
  MemoryPatch,
  MemoryProposal,
  MemoryProposalPage,
  MemoryProposalPatch,
  MessagePage
} from "../types";
import { ApiError, apiRequest } from "./client";

export const COMPANION_ID = "character_001";
export const COMPANION_NAME = "云翎";

export function getCurrentConversation(): Promise<Conversation> {
  return apiRequest(
    `/api/v1/conversations/current?companion_id=${encodeURIComponent(COMPANION_ID)}`
  );
}

export function createConversation(): Promise<Conversation> {
  return apiRequest("/api/v1/conversations", {
    method: "POST",
    body: JSON.stringify({ companion_id: COMPANION_ID })
  });
}

export function listMessages(
  conversationId: string,
  before?: string
): Promise<MessagePage> {
  const query = new URLSearchParams({ limit: "50" });
  if (before) {
    query.set("before", before);
  }
  return apiRequest(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/messages?${query}`
  );
}

export async function sendCompanionChat(
  payload: CompanionChatRequest
): Promise<CompanionChatResponse> {
  const response = await apiRequest<unknown>("/api/v1/chat", {
    method: "POST",
    body: JSON.stringify(payload)
  });
  if (!isCompanionChatResponse(response, payload)) throw invalidResponse();
  return response;
}

export async function reconcileCompanionChat(
  requestId: string,
  payload: CompanionChatRequest
): Promise<ChatReconciliation> {
  if (requestId !== payload.request_id) throw invalidResponse();
  const response = await apiRequest<unknown>(
    `/api/v1/chat-requests/${encodeURIComponent(requestId)}/reconcile`,
    {
      method: "POST",
      body: JSON.stringify(payload)
    }
  );
  if (!isChatReconciliation(response, payload)) throw invalidResponse();
  return response;
}

function invalidResponse(): ApiError {
  return new ApiError(
    "The server returned an invalid response.",
    200,
    null,
    { trustedJson: false, detailKind: "invalid" }
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function hasExactKeys(
  value: Record<string, unknown>,
  keys: readonly string[]
): boolean {
  const actual = Object.keys(value);
  return (
    actual.length === keys.length &&
    keys.every((key) => Object.hasOwn(value, key))
  );
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isTimestamp(value: unknown): value is string {
  return isNonEmptyString(value) && !Number.isNaN(Date.parse(value));
}

function isProductMessage(
  value: unknown,
  role: "user" | "assistant",
  conversationId: string
): boolean {
  if (!isRecord(value)) return false;
  if (
    !hasExactKeys(value, [
      "id",
      "conversation_id",
      "role",
      "content",
      "support_mode",
      "risk_level",
      "response_source",
      "created_at"
    ])
  ) {
    return false;
  }
  return (
    isNonEmptyString(value.id) &&
    value.conversation_id === conversationId &&
    value.role === role &&
    typeof value.content === "string" &&
    isNullableString(value.support_mode) &&
    isNullableString(value.risk_level) &&
    isNullableString(value.response_source) &&
    isTimestamp(value.created_at)
  );
}

function isMemoryProposal(value: unknown): boolean {
  if (!isRecord(value)) return false;
  if (
    !hasExactKeys(value, [
      "id",
      "companion_id",
      "kind",
      "content",
      "reason_code",
      "follow_up_at",
      "status",
      "created_at",
      "resolved_at"
    ])
  ) {
    return false;
  }
  return (
    isNonEmptyString(value.id) &&
    isNonEmptyString(value.companion_id) &&
    isNonEmptyString(value.kind) &&
    typeof value.content === "string" &&
    isNonEmptyString(value.reason_code) &&
    (value.follow_up_at === null || isTimestamp(value.follow_up_at)) &&
    isNonEmptyString(value.status) &&
    isTimestamp(value.created_at) &&
    (value.resolved_at === null || isTimestamp(value.resolved_at))
  );
}

function isCompanionChatResponse(
  value: unknown,
  payload: CompanionChatRequest
): value is CompanionChatResponse {
  if (!isRecord(value)) return false;
  if (
    !hasExactKeys(value, [
      "request_id",
      "conversation_id",
      "support_mode",
      "support_mode_source",
      "user_message",
      "assistant_message",
      "memory_proposals"
    ])
  ) {
    return false;
  }
  const supportModes = new Set(["listen", "comfort", "problem_solve", "neutral"]);
  const supportModeSources = new Set([
    "request_override",
    "explicit_text",
    "inferred",
    "preference_fallback",
    "error_fallback"
  ]);
  return (
    value.request_id === payload.request_id &&
    value.conversation_id === payload.conversation_id &&
    supportModes.has(value.support_mode as string) &&
    supportModeSources.has(value.support_mode_source as string) &&
    isProductMessage(value.user_message, "user", payload.conversation_id) &&
    isProductMessage(
      value.assistant_message,
      "assistant",
      payload.conversation_id
    ) &&
    Array.isArray(value.memory_proposals) &&
    value.memory_proposals.every(isMemoryProposal)
  );
}

function isChatReconciliation(
  value: unknown,
  payload: CompanionChatRequest
): value is ChatReconciliation {
  if (!isRecord(value) || typeof value.status !== "string") return false;
  if (value.status === "not_found") {
    return hasExactKeys(value, ["status"]);
  }
  if (value.status === "in_progress") {
    return (
      hasExactKeys(value, ["status", "retry_after_seconds"]) &&
      Number.isInteger(value.retry_after_seconds) &&
      (value.retry_after_seconds as number) >= 1
    );
  }
  if (value.status === "failed") {
    return (
      hasExactKeys(value, ["status", "failure_code"]) &&
      isNonEmptyString(value.failure_code)
    );
  }
  if (value.status === "succeeded") {
    return (
      hasExactKeys(value, ["status", "result"]) &&
      isCompanionChatResponse(value.result, payload)
    );
  }
  return false;
}

export function updateCompanionProfile(
  payload: CompanionProfileRequest
): Promise<AuthUser> {
  return apiRequest("/api/v1/me/companion-profile", {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export function listMemoryProposals(
  before?: string
): Promise<MemoryProposalPage> {
  const query = new URLSearchParams({ status: "pending", limit: "50" });
  if (before) query.set("before", before);
  return apiRequest(`/api/v1/memory-proposals?${query}`);
}

export function approveMemoryProposal(proposalId: string): Promise<Memory> {
  return apiRequest(
    `/api/v1/memory-proposals/${encodeURIComponent(proposalId)}/approve`,
    { method: "POST" }
  );
}

export function editMemoryProposal(
  proposalId: string,
  patch: MemoryProposalPatch
): Promise<Memory> {
  return apiRequest(
    `/api/v1/memory-proposals/${encodeURIComponent(proposalId)}`,
    { method: "PATCH", body: JSON.stringify(patch) }
  );
}

export function rejectMemoryProposal(
  proposalId: string
): Promise<MemoryProposal> {
  return apiRequest(
    `/api/v1/memory-proposals/${encodeURIComponent(proposalId)}/reject`,
    { method: "POST" }
  );
}

export function listMemories(before?: string): Promise<MemoryPage> {
  const query = new URLSearchParams({ limit: "50" });
  if (before) query.set("before", before);
  return apiRequest(`/api/v1/memories?${query}`);
}

export function patchMemory(
  memoryId: string,
  patch: MemoryPatch
): Promise<Memory> {
  return apiRequest(`/api/v1/memories/${encodeURIComponent(memoryId)}`, {
    method: "PATCH",
    body: JSON.stringify(patch)
  });
}

export function deleteMemory(memoryId: string): Promise<void> {
  return apiRequest(`/api/v1/memories/${encodeURIComponent(memoryId)}`, {
    method: "DELETE"
  });
}

export function listDueFollowUps(): Promise<MemoryPage> {
  return apiRequest("/api/v1/follow-ups/due?limit=1");
}

export function showFollowUp(memoryId: string): Promise<Memory> {
  return apiRequest(
    `/api/v1/follow-ups/${encodeURIComponent(memoryId)}/show`,
    { method: "POST" }
  );
}

export function dismissFollowUp(memoryId: string): Promise<Memory> {
  return apiRequest(
    `/api/v1/follow-ups/${encodeURIComponent(memoryId)}/dismiss`,
    { method: "POST" }
  );
}
