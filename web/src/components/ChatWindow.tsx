import { useEffect, useRef } from "react";

import type { ChatMessage } from "../types";
import { MessageBubble } from "./MessageBubble";

type ChatWindowProps = {
  characterDescription?: string;
  characterName?: string;
  loading: boolean;
  messages: ChatMessage[];
  onPlayAssistantMessage?: (message: ChatMessage) => void;
  onQuickPrompt?: (message: string) => Promise<void>;
  voicePlayback?: {
    currentTime: number;
    duration: number;
    loading: boolean;
    messageId: string;
    playing: boolean;
  } | null;
};

export function ChatWindow({
  characterDescription,
  characterName,
  loading,
  messages,
  onPlayAssistantMessage,
  onQuickPrompt,
  voicePlayback
}: ChatWindowProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, loading]);

  return (
    <section className="chat-window" aria-label="对话消息">
      {messages.length === 0 ? (
        <div className="welcome-card">
          <div className="welcome-avatar" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
          </div>
          <div className="welcome-copy">
            <h2>{characterName ?? "云翎"}</h2>
            <span>本地角色语音助手</span>
            <p>{characterDescription ?? "你好，我已经准备好和你进行文字或语音对话，也会根据记忆提供更贴近你的陪伴。"}</p>
          </div>
          <div className="quick-actions" aria-label="快捷操作">
            {[
              ["开始聊天", "你好，我们开始聊天吧。"],
              ["语音测试", "我想测试一下语音对话。"],
              ["查看记忆", "请简单说说你已经记住了哪些关于我的偏好。"]
            ].map(([label, prompt]) => (
              <button
                disabled={loading || !onQuickPrompt}
                key={label}
                onClick={() => {
                  if (onQuickPrompt) {
                    void onQuickPrompt(prompt);
                  }
                }}
                type="button"
              >
                <span aria-hidden="true" />
                <strong>{label}</strong>
              </button>
            ))}
          </div>
        </div>
      ) : (
        messages.map((message) => (
          <MessageBubble
            disabled={loading}
            key={message.id}
            message={message}
            onPlayAssistantMessage={onPlayAssistantMessage}
            playbackProgress={voicePlayback?.messageId === message.id ? voicePlayback : null}
          />
        ))
      )}
      {loading ? <div className="typing-indicator">角色正在回复...</div> : null}
      <div ref={bottomRef} />
    </section>
  );
}
