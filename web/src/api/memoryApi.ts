import type { MemoryTopic } from "../types";

type MemoryListResponse = {
  memory_index: string;
  topics: MemoryTopic[];
};

export async function listMemories(userId: string, characterId: string): Promise<MemoryTopic[]> {
  const params = new URLSearchParams({ user_id: userId, character_id: characterId });
  const response = await fetch(`/api/memory?${params.toString()}`);
  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }

  const payload = (await response.json()) as MemoryListResponse;
  return payload.topics;
}

export async function deleteMemoryTopic(
  userId: string,
  characterId: string,
  topicPath: string
): Promise<void> {
  const params = new URLSearchParams({ user_id: userId, character_id: characterId });
  const response = await fetch(`/api/memory/topics/${encodeURI(topicPath)}?${params.toString()}`, {
    method: "DELETE"
  });

  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
  } catch {
    // Fall through to the generic HTTP message.
  }

  return `Memory request failed with HTTP ${response.status}`;
}

