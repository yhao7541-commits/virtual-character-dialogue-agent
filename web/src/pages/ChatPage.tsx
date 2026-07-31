import { ChangeEvent, useEffect, useRef, useState } from "react";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";

import {
  createCharacter,
  deleteCharacter,
  listCharacters,
  updateCharacter,
} from "../api/characterApi";
import {
  deleteConversation,
  getConversation,
  listConversations,
  sendChatMessage,
} from "../api/chatApi";
import {
  cancelVoiceSynthesis,
  deleteVoice,
  sendVoiceChat,
  startVoiceSynthesis,
  uploadVoiceSamples,
  waitForVoiceSynthesis,
} from "../api/voiceApi";
import { CharacterEditor } from "../components/CharacterEditor";
import { ChatInput } from "../components/ChatInput";
import { ChatWindow } from "../components/ChatWindow";
import { CharacterSelector } from "../components/CharacterSelector";
import { ConversationList } from "../components/ConversationList";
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
  useCharacterId,
} from "../stores/characterStore";
import {
  getMessagesForCharacter,
  resetConversationDebugState,
  setMessages,
  setMessagesForCharacter,
  setRagChunks,
  useMessages,
  useRagChunks,
} from "../stores/chatStore";
import { clearTrace, setTrace, useTrace } from "../stores/traceStore";
import type {
  CharacterInput,
  CharacterSummary,
  ChatMessage,
  ConversationSummary,
  RagChunk,
  SkillTraceItem,
  User,
  VoiceProfile,
} from "../types";

const VOICE_ENABLED = import.meta.env.VITE_VOICE_ENABLED === "true";

type ChatPageProps = {
  developerMode: boolean;
  user: User;
};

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
  playing: boolean;
};

export default function ChatPage({ developerMode, user }: ChatPageProps) {
  const messages = useMessages();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const voiceJobIdRef = useRef<string | null>(null);
  const voicePollAbortRef = useRef<AbortController | null>(null);
  const [characters, setCharacters] = useState<CharacterSummary[]>([]);
  const selectedCharacterId = useCharacterId();
  const [windowStateByCharacter, setWindowStateByCharacter] = useState<
    Record<string, CharacterWindowState>
  >({});
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [charactersLoading, setCharactersLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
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
    if (!characters.some((item) => item.id === selectedCharacterId)) {
      return;
    }
    let active = true;
    setHistoryLoading(true);
    setError(null);
    listConversations(selectedCharacterId)
      .then(async (items) => {
        if (!active) {
          return;
        }
        setConversations(items);
        const rememberedId = windowStateByCharacter[selectedCharacterId]?.conversationId;
        const targetId = items.some((item) => item.id === rememberedId)
          ? rememberedId
          : items[0]?.id;
        if (targetId) {
          await loadConversationIntoWindow(
            selectedCharacterId,
            targetId,
            () => active,
          );
        } else {
          setMessagesForCharacter(selectedCharacterId, []);
          updateWindowState(selectedCharacterId, { conversationId: undefined });
          resetConversationDebugState();
        }
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "会话历史加载失败");
        }
      })
      .finally(() => {
        if (active) {
          setHistoryLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [characters, selectedCharacterId]);

  useEffect(() => {
    return () => {
      audioRef.current?.pause();
      audioRef.current = null;
      voicePollAbortRef.current?.abort();
      if (voiceJobIdRef.current) {
        void cancelVoiceSynthesis(voiceJobIdRef.current);
      }
    };
  }, []);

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
      },
    }));
  }

  async function loadConversationIntoWindow(
    characterId: string,
    conversationId: string,
    isActive: () => boolean = () => true,
  ) {
    const detail = await getConversation(conversationId);
    if (!isActive() || detail.character_id !== characterId) {
      return;
    }
    setMessagesForCharacter(
      characterId,
      detail.messages.map((message) => ({
        id: message.id,
        role: message.role,
        content: message.content,
        createdAt: message.created_at,
      })),
    );
    updateWindowState(characterId, { conversationId });
    resetConversationDebugState();
  }

  async function refreshConversations(characterId: string) {
    const items = await listConversations(characterId);
    if (getCharacterId() === characterId) {
      setConversations(items);
    }
    return items;
  }

  function handleSelectCharacter(characterId: string) {
    setCharacterId(characterId);
    setError(null);
  }

  function handleNewConversation() {
    updateWindowState(selectedCharacterId, { conversationId: undefined });
    setMessages([]);
    resetConversationDebugState();
    setError(null);
  }

  async function handleSelectConversation(conversationId: string) {
    setHistoryLoading(true);
    setError(null);
    try {
      await loadConversationIntoWindow(selectedCharacterId, conversationId);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "会话加载失败");
    } finally {
      setHistoryLoading(false);
    }
  }

  async function handleDeleteConversation(conversationId: string) {
    if (!window.confirm("确定删除这段会话吗？删除后无法恢复。")) {
      return;
    }
    setHistoryLoading(true);
    setError(null);
    try {
      await deleteConversation(conversationId);
      const items = await refreshConversations(selectedCharacterId);
      if (windowState.conversationId === conversationId) {
        if (items[0]) {
          await loadConversationIntoWindow(selectedCharacterId, items[0].id);
        } else {
          handleNewConversation();
        }
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "会话删除失败");
    } finally {
      setHistoryLoading(false);
    }
  }

  async function handleCreateCharacter(payload: CharacterInput) {
    const created = await createCharacter(payload);
    setCharacters((current) => [...current, created]);
    setCharacterId(created.id);
  }

  async function handleUpdateCharacter(
    characterId: string,
    payload: Partial<CharacterInput>,
  ) {
    const updated = await updateCharacter(characterId, payload);
    setCharacters((current) =>
      current.map((character) => character.id === characterId ? updated : character),
    );
  }

  async function handleDeleteCharacter(characterId: string) {
    await deleteCharacter(characterId);
    const remaining = characters.filter((character) => character.id !== characterId);
    setCharacters(remaining);
    setCharacterId(selectDefaultCharacter(remaining));
  }

  function refreshDebugPanels(
    nextRagChunks: RagChunk[],
    nextTrace: SkillTraceItem[],
  ) {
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
    setMessagesForCharacter(
      requestCharacterId,
      [...getMessagesForCharacter(requestCharacterId), userMessage],
    );

    try {
      const response = await sendChatMessage({
        character_id: requestCharacterId,
        conversation_id: requestWindowState.conversationId,
        message,
      });
      updateWindowState(requestCharacterId, {
        conversationId: response.conversation_id,
      });
      if (getCharacterId() === requestCharacterId) {
        refreshDebugPanels(response.rag_chunks, response.trace);
      }
      setMessagesForCharacter(
        requestCharacterId,
        [
          ...getMessagesForCharacter(requestCharacterId),
          createMessage("assistant", response.reply),
        ],
      );
      await refreshConversations(requestCharacterId);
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
        user_id: user.id,
        character_id: requestCharacterId,
        conversation_id: requestWindowState.conversationId,
        voice_id: requestWindowState.selectedVoiceId || undefined,
        audioFile,
      });
      const userMessage = createMessage("user", response.user_text);
      updateWindowState(requestCharacterId, {
        conversationId: response.conversation_id,
      });
      refreshDebugPanels([], response.trace);
      setMessagesForCharacter(
        requestCharacterId,
        [
          ...getMessagesForCharacter(requestCharacterId),
          userMessage,
          createMessage("assistant", response.reply_text),
        ],
      );
      await refreshConversations(requestCharacterId);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "语音对话失败");
      throw caught;
    } finally {
      setLoading(false);
    }
  }

  async function handlePlayAssistantMessage(message: ChatMessage) {
    if (voicePlayback?.messageId === message.id) {
      if (voicePlayback.loading) {
        await handleCancelVoiceGeneration();
        return;
      }
      const audio = audioRef.current;
      if (audio) {
        if (voicePlayback.playing) {
          audio.pause();
          setVoicePlayback((current) =>
            current ? { ...current, currentTime: audio.currentTime, playing: false } : null,
          );
        } else {
          if (audio.ended || audio.currentTime >= audio.duration) {
            audio.currentTime = 0;
          }
          await audio.play();
          setVoicePlayback((current) =>
            current ? { ...current, currentTime: audio.currentTime, playing: true } : null,
          );
        }
        return;
      }
    }

    if (voicePlayback?.loading) {
      await handleCancelVoiceGeneration();
    }
    const requestWindowState = getWindowState(selectedCharacterId);
    const playbackContext = {
      selectedVoiceId: requestWindowState.selectedVoiceId,
    };
    setError(null);
    audioRef.current?.pause();
    audioRef.current = null;
    const pollController = new AbortController();
    voicePollAbortRef.current = pollController;
    setVoicePlayback({
      currentTime: 0,
      duration: 0,
      loading: true,
      messageId: message.id,
      playing: false,
    });
    try {
      const created = await startVoiceSynthesis({
        text: message.content,
        voice_id: playbackContext.selectedVoiceId || undefined,
      });
      if (pollController.signal.aborted) {
        await cancelVoiceSynthesis(created.job_id);
        return;
      }
      voiceJobIdRef.current = created.job_id;
      const completed = await waitForVoiceSynthesis(
        created.job_id,
        pollController.signal,
      );
      if (!completed.audio_url) {
        throw new Error("语音已经生成，但音频地址不可用");
      }
      refreshDebugPanels(ragChunks, completed.trace);
      await playAudioUrl(completed.audio_url, message.id, audioRef, setVoicePlayback);
    } catch (caught) {
      if (!(caught instanceof DOMException && caught.name === "AbortError")) {
        setVoicePlayback(null);
        setError(caught instanceof Error ? caught.message : "语音播放失败");
      }
    } finally {
      if (voicePollAbortRef.current === pollController) {
        voicePollAbortRef.current = null;
        voiceJobIdRef.current = null;
      }
    }
  }

  async function handleCancelVoiceGeneration() {
    const jobId = voiceJobIdRef.current;
    voicePollAbortRef.current?.abort();
    voicePollAbortRef.current = null;
    voiceJobIdRef.current = null;
    setVoicePlayback(null);
    if (!jobId) {
      return;
    }
    try {
      await cancelVoiceSynthesis(jobId);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "取消语音生成失败");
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
        user_id: user.id,
        files,
        consent: {
          authorized: requestWindowState.voiceConsentChecked,
          speaker: "self",
          description: "本地授权录制音色",
          display_name: `本地音色 ${requestWindowState.voices.length + 1}`,
          ai_synthesis_acknowledged: true,
        },
      });
      updateWindowState(requestCharacterId, {
        selectedVoiceId: voice.id,
        voices: [...requestWindowState.voices, voice],
      });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "音色样本上传失败");
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteVoice(voiceId: string) {
    const requestWindowState = getWindowState(selectedCharacterId);
    setError(null);
    setLoading(true);
    try {
      await deleteVoice(voiceId);
      updateWindowState(selectedCharacterId, {
        selectedVoiceId:
          requestWindowState.selectedVoiceId === voiceId
            ? ""
            : requestWindowState.selectedVoiceId,
        voices: requestWindowState.voices.filter((voice) => voice.id !== voiceId),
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
            <h1>角色回声</h1>
            <p>
              {selectedCharacter
                ? `${selectedCharacter.name} · ${
                    selectedCharacter.is_builtin ? "系统角色" : "私人角色"
                  }`
                : "正在加载角色"}
            </p>
          </div>
        </div>
        <div className="privacy-status">
          <span aria-hidden="true" />
          会话与记忆仅当前账号可见
        </div>
      </header>

      <div className={`workspace-shell ${developerMode ? "developer-layout" : ""}`}>
        <aside className="role-column">
          <CharacterSelector
            characters={characters}
            loading={charactersLoading || loading}
            onSelect={handleSelectCharacter}
            selectedId={selectedCharacterId}
          />
          <ConversationList
            activeId={windowState.conversationId}
            conversations={conversations}
            loading={historyLoading}
            onCreate={handleNewConversation}
            onDelete={(conversationId) => void handleDeleteConversation(conversationId)}
            onSelect={(conversationId) => void handleSelectConversation(conversationId)}
          />
          <details className="sidebar-settings">
            <summary>
              <span>角色与语音设置</span>
              <small>创建角色、编辑设定和管理音色</small>
            </summary>
            <div className="sidebar-settings-content">
              <CharacterEditor
                character={selectedCharacter}
                disabled={charactersLoading || loading}
                onCreate={handleCreateCharacter}
                onDelete={handleDeleteCharacter}
                onUpdate={handleUpdateCharacter}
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
                      updateWindowState(selectedCharacterId, {
                        voiceConsentChecked: checked,
                      })
                    }
                  />
                  <label
                    className={`voice-sample-upload ${
                      !windowState.voiceConsentChecked || loading
                        ? "voice-sample-upload-disabled"
                        : ""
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
            </div>
          </details>
        </aside>

        <div className="chat-shell">
          <ChatWindow
            characterDescription={
              selectedCharacter?.welcome_description ?? selectedCharacter?.profile
            }
            characterName={selectedCharacter?.name}
            loading={loading || historyLoading}
            messages={messages}
            onQuickPrompt={handleSend}
            onPlayAssistantMessage={handlePlayAssistantMessage}
            voicePlayback={voicePlayback}
          />
          {error ? <div className="error-banner" role="alert">{error}</div> : null}
          <div className="composer-panel">
            {VOICE_ENABLED ? (
              <VoiceRecorder
                disabled={loading || charactersLoading}
                onAudioSubmit={handleVoiceSubmit}
              />
            ) : null}
            <ChatInput
              disabled={loading || historyLoading || charactersLoading}
              onSend={handleSend}
            />
            <p className="composer-note">
              AI 可能出错；重要信息请自行核实。记忆会在回复后于后台更新。
            </p>
          </div>
        </div>

        {developerMode ? (
          <aside className="insight-column">
            <RagContextPanel chunks={ragChunks} />
            <SkillTracePanel trace={trace} />
          </aside>
        ) : null}
      </div>
    </main>
  );
}

function createDefaultWindowState(): CharacterWindowState {
  return {
    selectedVoiceId: "",
    voiceConsentChecked: false,
    voices: [],
  };
}

function createMessage(role: "user" | "assistant", content: string): ChatMessage {
  return {
    id: `msg_${crypto.randomUUID()}`,
    role,
    content,
    createdAt: new Date().toISOString(),
  };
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
      messageId,
      playing: !audio.paused && !audio.ended,
    });
  };

  audio.addEventListener("loadedmetadata", updateProgress);
  audio.addEventListener("timeupdate", updateProgress);
  audio.addEventListener("ended", () => {
    updateProgress();
  });

  await audio.play();
  updateProgress();
}
