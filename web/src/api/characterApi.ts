import type { CharacterInput, CharacterSummary } from "../types";
import { apiRequest } from "./client";

export async function listCharacters(): Promise<CharacterSummary[]> {
  return apiRequest<CharacterSummary[]>("/api/v1/characters");
}

export function createCharacter(payload: CharacterInput): Promise<CharacterSummary> {
  return apiRequest<CharacterSummary>("/api/v1/characters", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateCharacter(
  characterId: string,
  payload: Partial<CharacterInput>,
): Promise<CharacterSummary> {
  return apiRequest<CharacterSummary>(
    `/api/v1/characters/${encodeURIComponent(characterId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteCharacter(characterId: string): Promise<void> {
  return apiRequest<void>(
    `/api/v1/characters/${encodeURIComponent(characterId)}`,
    { method: "DELETE" },
  );
}
