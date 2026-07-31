export type ChatRole = "user" | "assistant" | "system" | "tool";

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  createdAt: string;
};

export type SkillTraceItem = {
  skill: string;
  status: "ok" | "error" | "skipped";
  latency_ms: number;
  summary?: Record<string, unknown>;
  error?: string;
};

export type RagChunk = {
  content: string;
  source?: string;
  score?: number;
  metadata?: Record<string, unknown>;
};

export type MemoryItem = {
  id: string;
  user_id?: string;
  character_id?: string;
  memory_type: string;
  content: string;
  importance: number;
  confidence: number;
};

export type MemoryTopic = {
  path: string;
  name: string;
  description: string;
  type: string;
  keywords: string[];
  priority: number;
  updated_at?: string;
};

export type MemoryTopicDetail = MemoryTopic & {
  content: string;
};

export type CharacterSummary = {
  id: string;
  name: string;
  profile: string;
  personality: string;
  speaking_style: string;
  boundaries: string;
  welcome_description?: string | null;
  is_builtin: boolean;
  is_editable: boolean;
};

export type CharacterInput = {
  name: string;
  profile: string;
  personality: string;
  speaking_style: string;
  boundaries: string;
  welcome_description?: string | null;
};

export type ChatRequest = {
  character_id: string;
  conversation_id?: string;
  message: string;
};

export type ChatResponse = {
  conversation_id: string;
  reply: string;
  rag_used: boolean;
  rag_chunks: RagChunk[];
  memory_updates: Record<string, unknown>;
  trace: SkillTraceItem[];
};

export type User = {
  id: string;
  email: string;
  created_at: string;
};

export type AuthCredentials = {
  email: string;
  password: string;
};

export type ConversationSummary = {
  id: string;
  character_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
};

export type ConversationDetail = ConversationSummary & {
  user_id: string;
  messages: Array<{
    id: string;
    role: ChatRole;
    content: string;
    created_at: string;
  }>;
};

export type VoiceChatRequest = {
  user_id: string;
  character_id: string;
  conversation_id?: string;
  voice_id?: string;
  audioFile: File;
};

export type VoiceChatResponse = {
  conversation_id: string;
  user_text: string;
  reply_text: string;
  audio_url: string;
  trace: SkillTraceItem[];
};

export type VoiceTTSRequest = {
  text: string;
  voice_id?: string;
};

export type VoiceTTSResponse = {
  audio_url: string;
  trace: SkillTraceItem[];
};

export type VoiceTTSJobStatus =
  | "queued"
  | "running"
  | "completed"
  | "failed"
  | "cancelled";

export type VoiceTTSJob = {
  job_id: string;
  status: VoiceTTSJobStatus;
  audio_url?: string;
  error?: string;
  trace: SkillTraceItem[];
};

export type VoiceProfile = {
  id: string;
  user_id: string;
  display_name: string;
  sample_count: number;
  ai_synthesis_label: string;
  created_at: string;
  storage_path: string;
};

export type VoiceConsentPayload = {
  authorized: boolean;
  speaker: string;
  description: string;
  display_name?: string;
  ai_synthesis_acknowledged: boolean;
};

export type VoiceSampleUploadRequest = {
  user_id: string;
  files: File[];
  consent: VoiceConsentPayload;
};

export type HarnessReport = {
  run_id: string;
  suite_name: string;
  score: number;
  report: {
    scores?: Record<string, number>;
    failed_cases?: string[];
    [key: string]: unknown;
  };
  failed_cases: string[];
};
