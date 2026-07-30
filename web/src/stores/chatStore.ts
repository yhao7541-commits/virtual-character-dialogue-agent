import { useSyncExternalStore } from "react";

import type { ChatMessage, RagChunk } from "../types";
import { clearTrace } from "./traceStore";

type ChatListener = () => void;

const EMPTY_MESSAGES: ChatMessage[] = [];
const EMPTY_RAG_CHUNKS: RagChunk[] = [];

let activeCharacterId = "character_001";
let messagesByCharacter: Record<string, ChatMessage[]> = {};
let ragChunksByCharacter: Record<string, RagChunk[]> = {};
const listeners = new Set<ChatListener>();

export function setActiveChatCharacter(characterId: string) {
  activeCharacterId = safeCharacterId(characterId);
  emit();
}

export function setMessages(messages: ChatMessage[]) {
  setMessagesForCharacter(activeCharacterId, messages);
}

export function setMessagesForCharacter(
  characterId: string,
  messages: ChatMessage[],
) {
  messagesByCharacter = {
    ...messagesByCharacter,
    [safeCharacterId(characterId)]: messages.map(cloneMessage)
  };
  emit();
}

export function getMessages(): ChatMessage[] {
  return getMessagesForCharacter(activeCharacterId);
}

export function getMessagesForCharacter(characterId: string): ChatMessage[] {
  return (messagesByCharacter[safeCharacterId(characterId)] ?? EMPTY_MESSAGES).map(cloneMessage);
}

export function useMessages(): ChatMessage[] {
  return useSyncExternalStore(subscribeChat, getMessagesSnapshot, getMessagesSnapshot);
}

export function setRagChunks(chunks: RagChunk[]) {
  ragChunksByCharacter = {
    ...ragChunksByCharacter,
    [activeCharacterId]: chunks.map(cloneRagChunk)
  };
  emit();
}

export function getRagChunks(): RagChunk[] {
  return getRagChunksForCharacter(activeCharacterId);
}

export function getRagChunksForCharacter(characterId: string): RagChunk[] {
  return (ragChunksByCharacter[safeCharacterId(characterId)] ?? EMPTY_RAG_CHUNKS).map(cloneRagChunk);
}

export function useRagChunks(): RagChunk[] {
  return useSyncExternalStore(subscribeChat, getRagChunksSnapshot, getRagChunksSnapshot);
}

export function resetConversationDebugState() {
  setRagChunks([]);
  clearTrace();
}

function subscribeChat(listener: ChatListener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function emit() {
  listeners.forEach((listener) => listener());
}

function cloneMessage(message: ChatMessage): ChatMessage {
  return { ...message };
}

function cloneRagChunk(chunk: RagChunk): RagChunk {
  return {
    ...chunk,
    metadata: chunk.metadata ? { ...chunk.metadata } : undefined
  };
}

function getMessagesSnapshot(): ChatMessage[] {
  return messagesByCharacter[activeCharacterId] ?? EMPTY_MESSAGES;
}

function getRagChunksSnapshot(): RagChunk[] {
  return ragChunksByCharacter[activeCharacterId] ?? EMPTY_RAG_CHUNKS;
}

function safeCharacterId(characterId: string): string {
  return characterId.trim() || "character_001";
}
