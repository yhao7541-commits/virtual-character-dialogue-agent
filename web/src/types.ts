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

export type CharacterSummary = {
  id: string;
  name: string;
  profile: string;
  speaking_style: string;
  welcome_description?: string | null;
};

export type ChatRequest = {
  user_id: string;
  character_id: string;
  conversation_id?: string;
  message: string;
};

export type ChatResponse = {
  reply: string;
  rag_used: boolean;
  rag_chunks: RagChunk[];
  memory_updates: Record<string, unknown>;
  trace: SkillTraceItem[];
};

export type VoiceChatRequest = {
  user_id: string;
  character_id: string;
  conversation_id?: string;
  voice_id?: string;
  audioFile: File;
};

export type VoiceChatResponse = {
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

export type SupportPreference = "listen" | "comfort" | "problem_solve";

export type AuthUser = {
  id: string;
  email: string;
  support_preference: SupportPreference | null;
  onboarding_complete: boolean;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  user: AuthUser;
};

export type RegisterRequest = {
  email: string;
  password: string;
  adult_confirmed: boolean;
  terms_version: string;
  privacy_version: string;
  invite_code?: string;
};

export type LoginRequest = {
  email: string;
  password: string;
};

export type OnboardingRequest = {
  support_preference: SupportPreference;
  ai_disclosure_acknowledged: boolean;
};
