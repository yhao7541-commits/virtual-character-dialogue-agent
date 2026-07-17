import { ChangeEvent, useEffect, useRef, useState } from "react";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";

import { listCharacters } from "../api/characterApi";
import { sendChatMessage } from "../api/chatApi";
import {
  deleteVoice,
  sendVoiceChat,
  synthesizeVoiceReply,
  uploadVoiceSamples
} from "../api/voiceApi";
import { ChatInput } from "../components/ChatInput";
import { ChatWindow } from "../components/ChatWindow";
import { CharacterSelector } from "../components/CharacterSelector";
import { MemoryPanel } from "../components/MemoryPanel";
import { RagContextPanel } from "../components/RagContextPanel";
import { SkillTracePanel } from "../components/SkillTracePanel";
import { VoiceConsent } from "../components/VoiceConsent";
import { VoiceRecorder } from "../components/VoiceRecorder";
import { VoiceSelector } from "../components/VoiceSelector";
import {
  findCharacter,
  getCharacterId,
  selectDefaultCharacter,
  setCharacterId,
  useCharacterId
} from "../stores/characterStore";
import {
  getMessages,
  resetConversationDebugState,
  setMessages,
  setRagChunks,
  useMessages,
  useRagChunks
} from "../stores/chatStore";
import { clearTrace, setTrace, useTrace } from "../stores/traceStore";
import type { CharacterSummary, ChatMessage, RagChunk, SkillTraceItem, VoiceProfile } from "../types";

const USER_ID = "local_user";
const VOICE_ENABLED = import.meta.env.VITE_VOICE_ENABLED === "true";

type CharacterWindowState = {
  conversationId?: string;
  selectedVoiceId: string;
  voiceConsentChecked: boolean;
  voices: VoiceProfile[];
};

type VoicePlaybackState = {
  currentTime: number;
  duration: number;
  loading: boolean;
  messageId: string;
};

export default function ChatPage() {
  const messages = useMessages();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [characters, setCharacters] = useState<CharacterSummary[]>([]);
  const selectedCharacterId = useCharacterId();
  const [windowStateByCharacter, setWindowStateByCharacter] = useState<
    Record<string, CharacterWindowState>
  >({});
  const [loading, setLoading] = useState(false);
  const [charactersLoading, setCharactersLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [memoryRefreshToken, setMemoryRefreshToken] = useState(0);
  const [voicePlayback, setVoicePlayback] = useState<VoicePlaybackState | null>(null);
  const ragChunks = useRagChunks();
  const trace = useTrace();
  const windowState = getWindowState(selectedCharacterId);

  useEffect(() => {
    let active = true;

    listCharacters()
      .then((loadedCharacters) => {
        if (!active) {
          return;
        }
        setCharacters(loadedCharacters);
        setCharacterId(selectDefaultCharacter(loadedCharacters, getCharacterId()));
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "角色加载失败");
        }
      })
      .finally(() => {
        if (active) {
          setCharactersLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    return () => {
      audioRef.current?.pause();
      audioRef.current = null;
    };
  }, []);

  function handleSelectCharacter(characterId: string) {
    setCharacterId(characterId);
    setError(null);
  }

  function getWindowState(characterId: string): CharacterWindowState {
    return windowStateByCharacter[characterId] ?? createDefaultWindowState();
  }

  function updateWindowState(
    characterId: string,
    update: Partial<CharacterWindowState>,
  ) {
    setWindowStateByCharacter((current) => ({
      ...current,
      [characterId]: {
        ...(current[characterId] ?? createDefaultWindowState()),
        ...update,
      }
    }));
  }

  function refreshDebugPanels(nextRagChunks: RagChunk[], nextTrace: SkillTraceItem[]) {
    setRagChunks(nextRagChunks);
    setTrace(nextTrace);
  }

  async function handleSend(message: string) {
    const requestCharacterId = selectedCharacterId;
    const requestWindowState = getWindowState(requestCharacterId);
    setError(null);
    setRagChunks([]);
    clearTrace();
    setLoading(true);

    const userMessage = createMessage("user", message);
    setMessages([...getMessages(), userMessage]);

    try {
      const response = await sendChatMessage({
        user_id: USER_ID,
        character_id: requestCharacterId,
        conversation_id: requestWindowState.conversationId,
        message
      });
      updateWindowState(requestCharacterId, {
        conversationId:
          requestWindowState.conversationId ?? userMessage.id.replace("msg_", "conversation_")
      });
      refreshDebugPanels(response.rag_chunks, response.trace);
      if (hasMemoryUpdates(response.memory_updates)) {
        setMemoryRefreshToken((current) => current + 1);
      }
      setMessages([...getMessages(), createMessage("assistant", response.reply)]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "消息发送失败");
      throw caught;
    } finally {
      setLoading(false);
    }
  }

  async function handleVoiceSubmit(audioFile: File) {
    const requestCharacterId = selectedCharacterId;
    const requestWindowState = getWindowState(requestCharacterId);
    setError(null);
    setRagChunks([]);
    clearTrace();
    setLoading(true);

    try {
      const response = await sendVoiceChat({
        user_id: USER_ID,
        character_id: requestCharacterId,
        conversation_id: requestWindowState.conversationId,
        voice_id: requestWindowState.selectedVoiceId || undefined,
        audioFile
      });
      const userMessage = createMessage("user", response.user_text);
      updateWindowState(requestCharacterId, {
        conversationId:
          requestWindowState.conversationId ?? userMessage.id.replace("msg_", "conversation_")
      });
      refreshDebugPanels([], response.trace);
      setMessages([
        ...getMessages(),
        userMessage,
        createMessage("assistant", response.reply_text)
      ]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "语音对话失败");
      throw caught;
    } finally {
      setLoading(false);
    }
  }

  async function handlePlayAssistantMessage(message: ChatMessage) {
    const requestCharacterId = selectedCharacterId;
    const requestWindowState = getWindowState(requestCharacterId);
    const playbackContext = {
      selectedVoiceId: requestWindowState.selectedVoiceId
    };
    setError(null);
    audioRef.current?.pause();
    audioRef.current = null;
    setVoicePlayback({
      currentTime: 0,
      duration: 0,
      loading: true,
      messageId: message.id
    });

    try {
      const response = await synthesizeVoiceReply({
        text: message.content,
        voice_id: playbackContext.selectedVoiceId || undefined
      });
      refreshDebugPanels(ragChunks, response.trace);
      await playAudioUrl(response.audio_url, message.id, audioRef, setVoicePlayback);
    } catch (caught) {
      setVoicePlayback(null);
      setError(caught instanceof Error ? caught.message : "语音播放失败");
    }
  }

  async function handleVoiceSampleUpload(event: ChangeEvent<HTMLInputElement>) {
    const requestCharacterId = selectedCharacterId;
    const requestWindowState = getWindowState(requestCharacterId);
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (files.length === 0) {
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const voice = await uploadVoiceSamples({
        user_id: USER_ID,
        files,
        consent: {
          authorized: requestWindowState.voiceConsentChecked,
          speaker: "self",
          description: "本地授权录制音色",
          display_name: `本地音色 ${requestWindowState.voices.length + 1}`,
          ai_synthesis_acknowledged: true
        }
      });
      updateWindowState(requestCharacterId, {
        selectedVoiceId: voice.id,
        voices: [...requestWindowState.voices, voice]
      });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "音色样本上传失败");
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteVoice(voiceId: string) {
    const requestCharacterId = selectedCharacterId;
    const requestWindowState = getWindowState(requestCharacterId);
    setError(null);
    setLoading(true);
    try {
      await deleteVoice(voiceId);
      updateWindowState(requestCharacterId, {
        selectedVoiceId:
          requestWindowState.selectedVoiceId === voiceId ? "" : requestWindowState.selectedVoiceId,
        voices: requestWindowState.voices.filter((voice) => voice.id !== voiceId)
      });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "音色删除失败");
    } finally {
      setLoading(false);
    }
  }

  const selectedCharacter = findCharacter(characters, selectedCharacterId);

  return (
    <main className="chat-page">
      <header className="top-bar">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </div>
          <div>
            <h1>本地角色语音助手</h1>
            <p>{selectedCharacter ? `${selectedCharacter.name} · 本地语音角色` : "正在加载角色"}</p>
          </div>
        </div>
      </header>

      <div className="workspace-shell">
        <aside className="role-column">
          <CharacterSelector
            characters={characters}
            loading={charactersLoading || loading}
            onSelect={handleSelectCharacter}
            selectedId={selectedCharacterId}
          />
          <MemoryPanel
            characterId={selectedCharacterId}
            refreshToken={memoryRefreshToken}
            userId={USER_ID}
          />
          {VOICE_ENABLED ? (
            <section className="voice-library" aria-label="本地音色">
              <VoiceSelector
                disabled={loading}
                onDelete={handleDeleteVoice}
                onSelect={(voiceId) =>
                  updateWindowState(selectedCharacterId, { selectedVoiceId: voiceId })
                }
                selectedVoiceId={windowState.selectedVoiceId}
                voices={windowState.voices}
              />
              <VoiceConsent
                checked={windowState.voiceConsentChecked}
                disabled={loading}
                onChange={(checked) =>
                  updateWindowState(selectedCharacterId, { voiceConsentChecked: checked })
                }
              />
              <label
                className={`voice-sample-upload ${
                  !windowState.voiceConsentChecked || loading ? "voice-sample-upload-disabled" : ""
                }`}
              >
                上传音色样本
                <input
                  accept="audio/*"
                  disabled={!windowState.voiceConsentChecked || loading}
                  multiple
                  onChange={handleVoiceSampleUpload}
                  type="file"
                />
              </label>
            </section>
          ) : null}
        </aside>
        <div className="chat-shell">
          <ChatWindow
            characterDescription={selectedCharacter?.welcome_description ?? selectedCharacter?.profile}
            characterName={selectedCharacter?.name}
            loading={loading}
            messages={messages}
            onQuickPrompt={handleSend}
            onPlayAssistantMessage={handlePlayAssistantMessage}
            voicePlayback={voicePlayback}
          />
          {error ? <div className="error-banner">{error}</div> : null}
          <div className="composer-panel">
            {VOICE_ENABLED ? (
              <VoiceRecorder
                disabled={loading || charactersLoading}
                onAudioSubmit={handleVoiceSubmit}
              />
            ) : null}
            <ChatInput disabled={loading || charactersLoading} onSend={handleSend} />
          </div>
        </div>
        <aside className="debug-column">
          <RagContextPanel chunks={ragChunks} />
          <SkillTracePanel trace={trace} />
        </aside>
      </div>
    </main>
  );
}

function createDefaultWindowState(): CharacterWindowState {
  return {
    selectedVoiceId: "",
    voiceConsentChecked: false,
    voices: []
  };
}

function createMessage(role: "user" | "assistant", content: string): ChatMessage {
  return {
    id: `msg_${crypto.randomUUID()}`,
    role,
    content,
    createdAt: new Date().toISOString()
  };
}

function hasMemoryUpdates(memoryUpdates: Record<string, unknown>): boolean {
  return hasNonEmptyArray(memoryUpdates.saved) || hasNonEmptyArray(memoryUpdates.skipped);
}

function hasNonEmptyArray(value: unknown): boolean {
  return Array.isArray(value) && value.length > 0;
}

async function playAudioUrl(
  audioUrl: string,
  messageId: string,
  audioRef: MutableRefObject<HTMLAudioElement | null>,
  setVoicePlayback: Dispatch<SetStateAction<VoicePlaybackState | null>>,
): Promise<void> {
  const audio = new Audio(audioUrl);
  audioRef.current = audio;

  const updateProgress = () => {
    if (audioRef.current !== audio) {
      return;
    }
    setVoicePlayback({
      currentTime: audio.currentTime,
      duration: audio.duration,
      loading: false,
      messageId
    });
  };

  audio.addEventListener("loadedmetadata", updateProgress);
  audio.addEventListener("timeupdate", updateProgress);
  audio.addEventListener("ended", () => {
    updateProgress();
    if (audioRef.current === audio) {
      audioRef.current = null;
    }
  });

  await audio.play();
  updateProgress();
}
