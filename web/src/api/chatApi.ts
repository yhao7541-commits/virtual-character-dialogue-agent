import type {
  ChatRequest,
  ChatResponse,
  ConversationDetail,
  ConversationSummary,
} from "../types";
import { apiRequest } from "./client";

export async function sendChatMessage(payload: ChatRequest): Promise<ChatResponse> {
  return apiRequest<ChatResponse>("/api/v1/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listConversations(
  characterId?: string,
): Promise<ConversationSummary[]> {
  const params = characterId
    ? `?${new URLSearchParams({ character_id: characterId }).toString()}`
    : "";
  return apiRequest<ConversationSummary[]>(`/api/v1/conversations${params}`);
}

export function getConversation(conversationId: string): Promise<ConversationDetail> {
  return apiRequest<ConversationDetail>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return apiRequest<void>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    { method: "DELETE" },
  );
}
