import type { CharacterSummary } from "../types";

export async function listCharacters(): Promise<CharacterSummary[]> {
  const response = await fetch("/api/characters");
  if (!response.ok) {
    throw new Error(`Failed to load characters with HTTP ${response.status}`);
  }
  return response.json() as Promise<CharacterSummary[]>;
}
