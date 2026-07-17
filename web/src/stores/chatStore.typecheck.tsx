import type { ChatMessage, RagChunk } from "../types";
import {
  getMessages,
  getRagChunks,
  resetConversationDebugState,
  setMessages,
  setRagChunks,
  useMessages,
  useRagChunks
} from "./chatStore";
import { getCharacterId, setCharacterId, useCharacterId } from "./characterStore";

const messages: ChatMessage[] = [
  { id: "msg_1", role: "user", content: "hello", createdAt: "2026-05-25T00:00:00Z" }
];
const chunks: RagChunk[] = [{ content: "chunk", source: "source.md", score: 0.5 }];

setMessages(messages);
setRagChunks(chunks);
setCharacterId("character_001");
resetConversationDebugState();

const messageSnapshot: ChatMessage[] = getMessages();
const ragSnapshot: RagChunk[] = getRagChunks();
const characterId: string = getCharacterId();
const useMessagesHook: () => ChatMessage[] = useMessages;
const useRagChunksHook: () => RagChunk[] = useRagChunks;
const useCharacterIdHook: () => string = useCharacterId;

void messageSnapshot;
void ragSnapshot;
void characterId;
void useMessagesHook;
void useRagChunksHook;
void useCharacterIdHook;

