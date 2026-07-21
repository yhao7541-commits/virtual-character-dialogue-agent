import type { Memory } from "../types";

type FollowUpCardProps = {
  companionName: string;
  followUp: Memory;
  busy?: boolean;
  onContinue: () => void;
  onDismiss: () => void;
};

export function FollowUpCard({
  companionName,
  followUp,
  busy = false,
  onContinue,
  onDismiss
}: FollowUpCardProps) {
  return (
    <article className="follow-up-card">
      <p className="card-label">{companionName}想起了你提过的事</p>
      <p>{followUp.content}</p>
      <div className="card-actions">
        <button disabled={busy} onClick={onContinue} type="button">继续聊</button>
        <button disabled={busy} onClick={onDismiss} type="button">先忽略</button>
      </div>
    </article>
  );
}
