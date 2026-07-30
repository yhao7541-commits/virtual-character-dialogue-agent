import type { MemoryTopic, MemoryTopicDetail } from "../types";
import { apiRequest } from "./client";

type MemoryListResponse = {
  memory_index: string;
  topics: MemoryTopic[];
};

export async function listMemories(characterId: string): Promise<MemoryTopic[]> {
  const params = new URLSearchParams({ character_id: characterId });
  const payload = await apiRequest<MemoryListResponse>(
    `/api/v1/memory?${params.toString()}`,
  );
  return payload.topics;
}

export async function deleteMemoryTopic(
  characterId: string,
  topicPath: string
): Promise<void> {
  const params = new URLSearchParams({ character_id: characterId });
  return apiRequest<void>(
    `/api/v1/memory/topics/${encodeURI(topicPath)}?${params.toString()}`,
    { method: "DELETE" },
  );
}

export function getMemoryTopic(
  characterId: string,
  topicPath: string,
): Promise<MemoryTopicDetail> {
  const params = new URLSearchParams({ character_id: characterId });
  return apiRequest<MemoryTopicDetail>(
    `/api/v1/memory/topics/${encodeURI(topicPath)}?${params.toString()}`,
  );
}

export function updateMemoryTopic(
  characterId: string,
  topicPath: string,
  payload: { description: string; content: string },
): Promise<MemoryTopicDetail> {
  const params = new URLSearchParams({ character_id: characterId });
  return apiRequest<MemoryTopicDetail>(
    `/api/v1/memory/topics/${encodeURI(topicPath)}?${params.toString()}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}
