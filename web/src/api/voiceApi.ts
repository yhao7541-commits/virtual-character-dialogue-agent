import type {
  VoiceChatRequest,
  VoiceChatResponse,
  VoiceProfile,
  VoiceSampleUploadRequest,
  VoiceTTSRequest,
  VoiceTTSResponse
} from "../types";

export async function sendVoiceChat(payload: VoiceChatRequest): Promise<VoiceChatResponse> {
  const form = new FormData();
  form.append("user_id", payload.user_id);
  form.append("character_id", payload.character_id);
  form.append("audio_file", payload.audioFile);
  if (payload.conversation_id) {
    form.append("conversation_id", payload.conversation_id);
  }
  if (payload.voice_id) {
    form.append("voice_id", payload.voice_id);
  }

  const response = await fetch("/api/voice-chat", {
    method: "POST",
    body: form
  });

  if (!response.ok) {
    const message = await readErrorMessage(response);
    throw new Error(message);
  }

  return response.json() as Promise<VoiceChatResponse>;
}

export async function synthesizeVoiceReply(
  payload: VoiceTTSRequest
): Promise<VoiceTTSResponse> {
  const form = new FormData();
  form.append("text", payload.text);
  if (payload.voice_id) {
    form.append("voice_id", payload.voice_id);
  }

  const response = await fetch("/api/voice-tts", {
    method: "POST",
    body: form
  });

  if (!response.ok) {
    const message = await readErrorMessage(response);
    throw new Error(message);
  }

  return response.json() as Promise<VoiceTTSResponse>;
}

export async function loadVoices(userId: string): Promise<VoiceProfile[]> {
  const response = await fetch(`/api/voices?user_id=${encodeURIComponent(userId)}`);

  if (!response.ok) {
    const message = await readErrorMessage(response);
    throw new Error(message);
  }

  return response.json() as Promise<VoiceProfile[]>;
}

export async function uploadVoiceSamples(
  payload: VoiceSampleUploadRequest
): Promise<VoiceProfile> {
  const form = new FormData();
  form.append("user_id", payload.user_id);
  form.append("consent", JSON.stringify(payload.consent));
  payload.files.forEach((file) => form.append("files", file));

  const response = await fetch("/api/voices", {
    method: "POST",
    body: form
  });

  if (!response.ok) {
    const message = await readErrorMessage(response);
    throw new Error(message);
  }

  return response.json() as Promise<VoiceProfile>;
}

export async function deleteVoice(voiceId: string): Promise<void> {
  const response = await fetch(`/api/voices/${encodeURIComponent(voiceId)}`, {
    method: "DELETE"
  });

  if (!response.ok) {
    const message = await readErrorMessage(response);
    throw new Error(message);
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

  return `Voice chat request failed with HTTP ${response.status}`;
}
