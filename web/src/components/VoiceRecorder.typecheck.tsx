import type { ReactElement } from "react";

import { sendVoiceChat } from "../api/voiceApi";
import type { VoiceChatResponse } from "../types";
import { VoiceRecorder } from "./VoiceRecorder";

const renderedRecorder: ReactElement = (
  <VoiceRecorder disabled={false} onAudioSubmit={async (_file: File) => {}} />
);
const voiceChatFn: (payload: {
  character_id: string;
  conversation_id?: string;
  audioFile: File;
}) => Promise<VoiceChatResponse> = sendVoiceChat;

void renderedRecorder;
void voiceChatFn;
