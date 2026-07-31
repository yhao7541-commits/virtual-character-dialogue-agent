import type {
  VoiceChatRequest,
  VoiceChatResponse,
  VoiceProfile,
  VoiceSampleUploadRequest,
  VoiceTTSJob,
  VoiceTTSRequest,
} from "../types";
import { apiRequest } from "./client";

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

export function startVoiceSynthesis(
  payload: VoiceTTSRequest
): Promise<VoiceTTSJob> {
  return apiRequest<VoiceTTSJob>("/api/v1/voice/tts-jobs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getVoiceSynthesis(
  jobId: string,
  signal?: AbortSignal,
): Promise<VoiceTTSJob> {
  return apiRequest<VoiceTTSJob>(
    `/api/v1/voice/tts-jobs/${encodeURIComponent(jobId)}`,
    { signal },
  );
}

export function cancelVoiceSynthesis(jobId: string): Promise<VoiceTTSJob> {
  return apiRequest<VoiceTTSJob>(
    `/api/v1/voice/tts-jobs/${encodeURIComponent(jobId)}`,
    { method: "DELETE" },
  );
}

export async function waitForVoiceSynthesis(
  jobId: string,
  signal: AbortSignal,
): Promise<VoiceTTSJob> {
  while (true) {
    const job = await getVoiceSynthesis(jobId, signal);
    if (job.status === "completed") {
      return job;
    }
    if (job.status === "failed") {
      throw new Error(job.error || "语音生成失败，请稍后重试");
    }
    if (job.status === "cancelled") {
      throw new DOMException("Voice generation cancelled", "AbortError");
    }
    await abortableDelay(180, signal);
  }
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

function abortableDelay(durationMs: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Voice generation cancelled", "AbortError"));
      return;
    }
    const timer = window.setTimeout(resolve, durationMs);
    signal.addEventListener(
      "abort",
      () => {
        window.clearTimeout(timer);
        reject(new DOMException("Voice generation cancelled", "AbortError"));
      },
      { once: true },
    );
  });
}
