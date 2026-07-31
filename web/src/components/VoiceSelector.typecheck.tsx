import type { ReactElement } from "react";

import { loadVoices } from "../api/voiceApi";
import type { VoiceProfile } from "../types";
import { VoiceSelector } from "./VoiceSelector";

const voices: VoiceProfile[] = [
  {
    id: "voice_local",
    display_name: "Local voice",
    sample_count: 1,
    ai_synthesis_label: "AI synthesized voice from locally authorized samples",
    created_at: "2026-05-25T00:00:00Z"
  }
];

const renderedSelector: ReactElement = (
  <VoiceSelector
    onSelect={(_voiceId: string) => {}}
    selectedVoiceId=""
    voices={voices}
  />
);
const loadFn: () => Promise<VoiceProfile[]> = loadVoices;

void renderedSelector;
void loadFn;
