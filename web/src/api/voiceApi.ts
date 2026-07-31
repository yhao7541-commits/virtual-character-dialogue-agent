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
  form.append("character_id", payload.character_id);
  form.append("audio_file", payload.audioFile);
  if (payload.conversation_id) {
    form.append("conversation_id", payload.conversation_id);
  }

  return apiRequest<VoiceChatResponse>("/api/v1/voice/chat", {
    method: "POST",
    body: form,
  });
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

export function loadVoices(): Promise<VoiceProfile[]> {
  return apiRequest<VoiceProfile[]>("/api/v1/voice/profiles");
}

export async function uploadVoiceSamples(
  payload: VoiceSampleUploadRequest
): Promise<VoiceProfile> {
  const form = new FormData();
  form.append("consent", JSON.stringify(payload.consent));
  payload.files.forEach((file) => form.append("files", file));

  return apiRequest<VoiceProfile>("/api/v1/voice/profiles", {
    method: "POST",
    body: form,
  });
}

export function deleteVoice(voiceId: string): Promise<void> {
  return apiRequest<void>(
    `/api/v1/voice/profiles/${encodeURIComponent(voiceId)}`,
    { method: "DELETE" },
  );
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
