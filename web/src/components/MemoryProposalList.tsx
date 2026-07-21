import { useState } from "react";

import {
  approveMemoryProposal,
  editMemoryProposal,
  rejectMemoryProposal
} from "../api/companionApi";
import { ApiError } from "../api/client";
import type { MemoryProposal } from "../types";

const REASON_LABELS: Record<string, string> = {
  future_event: "你提到了一件未来要发生的事",
  explicit_follow_up: "你希望之后再聊聊这件事",
  stated_preference: "这是你明确表达的偏好",
  emotion_context: "这能帮助我更连贯地理解你的感受"
};

type MemoryProposalListProps = {
  proposals: MemoryProposal[];
  accountId: string;
  conversationId: string;
  generation: number;
  companionName: string;
  isCurrent: (generation: number, accountId: string, conversationId?: string) => boolean;
  onRemove: (proposalId: string) => void;
  onError: (message: string) => void;
};

export function MemoryProposalList(props: MemoryProposalListProps) {
  return (
    <>
      {props.proposals.map((proposal) => (
        <MemoryProposalCard key={`${props.generation}:${proposal.id}`} {...props} proposal={proposal} />
      ))}
    </>
  );
}

function MemoryProposalCard({
  proposal,
  onRemove,
  onError,
  generation,
  accountId,
  conversationId,
  companionName,
  isCurrent
}: MemoryProposalListProps & { proposal: MemoryProposal }) {
  const [editing, setEditing] = useState(false);
  const [content, setContent] = useState(proposal.content);
  const [followUpAt, setFollowUpAt] = useState(toLocalDateTime(proposal.follow_up_at));
  const [saving, setSaving] = useState(false);

  async function act(action: () => Promise<unknown>) {
    if (!isCurrent(generation, accountId, conversationId)) return;
    setSaving(true);
    onError("");
    try {
      await action();
      if (!isCurrent(generation, accountId, conversationId)) return;
      onRemove(proposal.id);
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (caught instanceof ApiError && caught.status === 422 && caught.detail === "sensitive_memory_content") {
        onError("这条内容较敏感，不能保存为长期记忆。你仍然可以继续聊天。");
      } else {
        onError(caught instanceof Error ? caught.message : "记忆操作失败，请稍后重试。");
      }
    } finally {
      if (isCurrent(generation, accountId, conversationId)) setSaving(false);
    }
  }

  return (
    <article className="memory-proposal-card">
      <p className="card-label">{companionName}想先问问你</p>
      <p className="proposal-reason">
        为什么建议记住：{REASON_LABELS[proposal.reason_code] ?? "这可能帮助之后的陪伴更连贯"}
      </p>
      {editing ? (
        <div className="proposal-edit-fields">
          <label>
            想记住的内容
            <input maxLength={500} onChange={(event) => setContent(event.target.value)} value={content} />
          </label>
          <label>
            可选回访时间
            <input onChange={(event) => setFollowUpAt(event.target.value)} type="datetime-local" value={followUpAt} />
          </label>
        </div>
      ) : (
        <>
          <p className="proposal-content">{proposal.content}</p>
          <p className="proposal-follow-up">
            可选回访时间：{proposal.follow_up_at ? formatDate(proposal.follow_up_at) : "未设置"}
          </p>
        </>
      )}
      <div className="card-actions proposal-actions">
        <button disabled={saving} onClick={() => void act(() => approveMemoryProposal(proposal.id))} type="button">记住</button>
        {editing ? (
          <button
            disabled={saving || !content.trim()}
            onClick={() => void act(() => editMemoryProposal(proposal.id, {
              content: content.trim(),
              follow_up_at: followUpAt ? new Date(followUpAt).toISOString() : null
            }))}
            type="button"
          >
            确认修改
          </button>
        ) : (
          <button disabled={saving} onClick={() => setEditing(true)} type="button">修改后记住</button>
        )}
        <button disabled={saving} onClick={() => void act(() => rejectMemoryProposal(proposal.id))} type="button">不记</button>
      </div>
    </article>
  );
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date(value));
}

function toLocalDateTime(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}
