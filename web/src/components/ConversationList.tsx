import type { ConversationSummary } from "../types";

type ConversationListProps = {
  conversations: ConversationSummary[];
  activeId?: string;
  loading: boolean;
  onCreate: () => void;
  onDelete: (conversationId: string) => void;
  onSelect: (conversationId: string) => void;
};

export function ConversationList({
  conversations,
  activeId,
  loading,
  onCreate,
  onDelete,
  onSelect,
}: ConversationListProps) {
  return (
    <section className="conversation-panel" aria-label="历史会话">
      <div className="section-heading-row">
        <div>
          <h2>会话</h2>
          <p>每个角色拥有独立历史</p>
        </div>
        <button disabled={loading} onClick={onCreate} type="button">
          新对话
        </button>
      </div>

      {loading ? <div className="conversation-skeleton" aria-label="正在加载会话" /> : null}
      {!loading && conversations.length === 0 ? (
        <div className="conversation-empty">
          <strong>还没有历史</strong>
          <span>发送第一条消息后，会话会自动保存在这里。</span>
        </div>
      ) : null}

      {conversations.length > 0 ? (
        <ol className="conversation-list">
          {conversations.map((conversation) => (
            <li
              className={conversation.id === activeId ? "active" : ""}
              key={conversation.id}
            >
              <button
                className="conversation-select"
                disabled={loading}
                onClick={() => onSelect(conversation.id)}
                type="button"
              >
                <strong>{conversation.title}</strong>
                <span>
                  {formatUpdatedAt(conversation.updated_at)}
                  {" · "}
                  {conversation.message_count} 条
                </span>
              </button>
              <button
                aria-label={`删除会话：${conversation.title}`}
                className="conversation-delete"
                disabled={loading}
                onClick={() => onDelete(conversation.id)}
                type="button"
              >
                删除
              </button>
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
function formatUpdatedAt(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "刚刚";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}
