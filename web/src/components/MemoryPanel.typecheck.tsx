import type { ReactElement } from "react";

import { deleteMemoryTopic, listMemories } from "../api/memoryApi";
import type { MemoryTopic } from "../types";
import { MemoryPanel } from "./MemoryPanel";

const sampleTopic: MemoryTopic = {
  path: "topics/preferences.md",
  name: "用户偏好",
  description: "用户长期稳定的交互偏好",
  type: "preference",
  keywords: ["严谨"],
  priority: 5,
  updated_at: ""
};

const renderedPanel: ReactElement = (
  <MemoryPanel characterId="character_001" refreshToken={1} userId="local_user" />
);
const listFn: (userId: string, characterId: string) => Promise<MemoryTopic[]> = listMemories;
const deleteFn: (
  userId: string,
  characterId: string,
  topicPath: string
) => Promise<void> = deleteMemoryTopic;

void sampleTopic;
void renderedPanel;
void listFn;
void deleteFn;
