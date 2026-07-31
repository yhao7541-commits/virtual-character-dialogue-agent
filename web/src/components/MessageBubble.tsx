import type { ChatMessage } from "../types";

type MessageBubbleProps = {
  disabled?: boolean;
  message: ChatMessage;
  onPlayAssistantMessage?: (message: ChatMessage) => void;
  playbackProgress?: {
    currentTime: number;
    duration: number;
    loading: boolean;
    playing: boolean;
  } | null;
};

export function MessageBubble({
  disabled = false,
  message,
  onPlayAssistantMessage,
  playbackProgress
}: MessageBubbleProps) {
  const progressDuration = safeDuration(playbackProgress?.duration);
  const progressCurrentTime = safeTime(playbackProgress?.currentTime);
  const progressValue = progressDuration > 0 ? Math.min(progressCurrentTime, progressDuration) : 0;

  return (
    <article className={`message message-${message.role}`}>
      {message.role === "assistant" ? (
        <div className="agent-avatar" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
      ) : null}
      <div className="message-card">
        <div className="message-meta">
          <span>{message.role === "user" ? "你" : "角色"}</span>
          <time dateTime={message.createdAt}>
            {new Date(message.createdAt).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit"
            })}
          </time>
        </div>
        <p>{message.content}</p>
        {message.role === "assistant" && onPlayAssistantMessage ? (
          <div className="message-actions">
            <button
              disabled={disabled && !playbackProgress}
              onClick={() => onPlayAssistantMessage(message)}
              type="button"
            >
              {getVoiceActionLabel(playbackProgress)}
            </button>
          </div>
        ) : null}
        {message.role === "assistant" && playbackProgress ? (
          <div className="voice-playback-progress">
            <progress
              aria-label="语音播放进度"
              max={progressDuration || 1}
              value={progressValue}
            />
            <span>
              {formatPlaybackTime(progressCurrentTime)} /{" "}
              {progressDuration > 0 ? formatPlaybackTime(progressDuration) : "--:--"}
            </span>
          </div>
        ) : null}
      </div>
    </article>
  );
}

function getVoiceActionLabel(
  playbackProgress: MessageBubbleProps["playbackProgress"],
): string {
  if (playbackProgress?.loading) {
    return "取消生成";
  }
  if (playbackProgress?.playing) {
    return "暂停播放";
  }
  if (playbackProgress && playbackProgress.currentTime > 0) {
    return "继续播放";
  }
  return "播放语音";
}

function safeDuration(value: number | undefined): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
}

function safeTime(value: number | undefined): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
}

function formatPlaybackTime(value: number): string {
  const seconds = Math.floor(value);
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  return `${minutes}:${remainingSeconds.toString().padStart(2, "0")}`;
}
