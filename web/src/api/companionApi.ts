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
import { apiRequest } from "./client";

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

export function sendCompanionChat(
  payload: CompanionChatRequest
): Promise<CompanionChatResponse> {
  return apiRequest("/api/v1/chat", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function reconcileCompanionChat(
  requestId: string,
  payload: CompanionChatRequest
): Promise<ChatReconciliation> {
  return apiRequest(
    `/api/v1/chat-requests/${encodeURIComponent(requestId)}/reconcile`,
    {
      method: "POST",
      body: JSON.stringify(payload)
    }
  );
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
