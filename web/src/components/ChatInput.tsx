import { FormEvent, KeyboardEvent, useState } from "react";

type ChatInputProps = {
  disabled: boolean;
  onSend: (message: string) => Promise<void>;
};

export function ChatInput({ disabled, onSend }: ChatInputProps) {
  const [draft, setDraft] = useState("");

  async function handleSubmit(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const message = draft.trim();
    if (!message || disabled) {
      return;
    }

    try {
      await onSend(message);
      setDraft("");
    } catch {
      // Keep the draft so the user can retry or edit the failed message.
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  }

  return (
    <form className="chat-input" onSubmit={handleSubmit}>
      <div className="composer-field">
        <textarea
          aria-label="输入消息"
          disabled={disabled}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="输入消息..."
          rows={3}
          value={draft}
        />
      </div>
      <button disabled={disabled || !draft.trim()} type="submit">
        发送
      </button>
    </form>
  );
}
