import { useSyncExternalStore } from "react";

import type { CharacterSummary } from "../types";
import { setActiveChatCharacter } from "./chatStore";
import { setActiveTraceCharacter } from "./traceStore";

type CharacterListener = () => void;

let currentCharacterId = "character_001";
const listeners = new Set<CharacterListener>();

export function setCharacterId(characterId: string) {
  currentCharacterId = characterId.trim() || "character_001";
  setActiveChatCharacter(currentCharacterId);
  setActiveTraceCharacter(currentCharacterId);
  listeners.forEach((listener) => listener());
}

export function getCharacterId(): string {
  return currentCharacterId;
}

export function useCharacterId(): string {
  return useSyncExternalStore(subscribeCharacter, getCharacterId, getCharacterId);
}

export function selectDefaultCharacter(
  characters: CharacterSummary[],
  currentId?: string
): string {
  if (currentId && characters.some((character) => character.id === currentId)) {
    return currentId;
  }

  return characters[0]?.id ?? "character_001";
}

function subscribeCharacter(listener: CharacterListener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function findCharacter(
  characters: CharacterSummary[],
  characterId: string
): CharacterSummary | undefined {
  return characters.find((character) => character.id === characterId);
}
