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
  companion_name: string | null;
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
  companion_name: string;
  support_preference: SupportPreference;
  ai_disclosure_acknowledged: boolean;
};

export type CompanionProfileRequest = {
  companion_name: string;
};

export type Conversation = {
  id: string;
  companion_id: string;
  status: "active" | "archived";
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ProductMessage = {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  support_mode: string | null;
  risk_level: string | null;
  response_source: string | null;
  created_at: string;
};

export type MessagePage = {
  items: ProductMessage[];
  next_cursor: string | null;
};

export type SupportModeSource =
  | "request_override"
  | "explicit_text"
  | "inferred"
  | "preference_fallback"
  | "error_fallback";

export type CompanionChatRequest = {
  conversation_id: string;
  request_id: string;
  message: string;
  support_mode?: SupportPreference;
  follow_up_memory_id?: string;
};

export type MemoryProposal = {
  id: string;
  companion_id: string;
  kind: string;
  content: string;
  reason_code: string;
  follow_up_at: string | null;
  status: string;
  created_at: string;
  resolved_at: string | null;
};

export type CompanionChatResponse = {
  request_id: string;
  conversation_id: string;
  support_mode: SupportPreference | "neutral";
  support_mode_source: SupportModeSource;
  user_message: ProductMessage;
  assistant_message: ProductMessage;
  memory_proposals: MemoryProposal[];
};

export type ChatReconciliation =
  | { status: "not_found" }
  | { status: "in_progress"; retry_after_seconds: number }
  | { status: "failed"; failure_code: string }
  | { status: "succeeded"; result: CompanionChatResponse };

export type FollowUpStatus =
  | "none"
  | "pending"
  | "shown"
  | "completed"
  | "dismissed";

export type Memory = {
  id: string;
  companion_id: string;
  kind: string;
  content: string;
  follow_up_at: string | null;
  follow_up_status: FollowUpStatus;
  follow_up_shown_at: string | null;
  follow_up_resolved_at: string | null;
  created_at: string;
  updated_at: string;
};

export type MemoryProposalPage = {
  items: MemoryProposal[];
  next_cursor: string | null;
};

export type MemoryPage = {
  items: Memory[];
  next_cursor: string | null;
};

export type MemoryProposalPatch = {
  content?: string;
  follow_up_at?: string | null;
};

export type MemoryPatch = MemoryProposalPatch;
