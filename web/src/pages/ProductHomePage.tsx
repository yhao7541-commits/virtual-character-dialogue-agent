import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent
} from "react";

import { logout } from "../api/authApi";
import {
  COMPANION_NAME,
  approveMemoryProposal,
  createConversation,
  dismissFollowUp,
  editMemoryProposal,
  getCurrentConversation,
  listDueFollowUps,
  listMemoryProposals,
  listMessages,
  rejectMemoryProposal,
  sendCompanionChat,
  showFollowUp
} from "../api/companionApi";
import { ApiError } from "../api/client";
import { clearAuth } from "../stores/authStore";
import {
  clearFollowUpShowCandidate,
  clearPendingScope,
  loadFollowUpShowCandidate,
  loadPendingTurn,
  saveFollowUpShowCandidate,
  savePendingTurn,
  type PendingTurn
} from "../stores/productChatStore";
import type {
  AuthUser,
  Conversation,
  Memory,
  MemoryProposal,
  ProductMessage,
  SupportPreference
} from "../types";

const SUPPORT_CHOICES: Array<{
  label: string;
  value: SupportPreference;
}> = [
  { label: "听我说说", value: "listen" },
  { label: "安慰我一下", value: "comfort" },
  { label: "陪我理一理", value: "problem_solve" }
];

type ProductHomePageProps = {
  user: AuthUser;
};

export default function ProductHomePage({ user }: ProductHomePageProps) {
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<ProductMessage[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [proposals, setProposals] = useState<MemoryProposal[]>([]);
  const [followUp, setFollowUp] = useState<Memory | null>(null);
  const [followUpMemoryId, setFollowUpMemoryId] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingTurn | null>(null);
  const [message, setMessage] = useState("");
  const [supportMode, setSupportMode] = useState<SupportPreference>();
  const [initializing, setInitializing] = useState(true);
  const [sending, setSending] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [initializationError, setInitializationError] = useState<string | null>(
    null
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [followUpSyncError, setFollowUpSyncError] = useState<string | null>(null);
  const [syncingFollowUp, setSyncingFollowUp] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const generationRef = useRef(0);
  const accountIdRef = useRef(user.id);
  const conversationIdRef = useRef<string | null>(null);
  const followUpRef = useRef<Memory | null>(null);
  const scrollToBottomRef = useRef<ScrollBehavior | null>(null);
  const loadingHistoryRef = useRef(false);
  accountIdRef.current = user.id;
  followUpRef.current = followUp;

  function isCurrent(
    generation: number,
    accountId: string,
    conversationId?: string
  ): boolean {
    return (
      generation === generationRef.current &&
      accountId === accountIdRef.current &&
      (conversationId === undefined ||
        conversationId === conversationIdRef.current)
    );
  }

  function invalidateGeneration(): void {
    generationRef.current += 1;
    conversationIdRef.current = null;
  }

  const initializeConversation = useCallback(
    async (draftToPreserve?: string) => {
      const generation = ++generationRef.current;
      const accountId = user.id;
      conversationIdRef.current = null;
      followUpRef.current = null;
      scrollToBottomRef.current = null;
      loadingHistoryRef.current = false;
      setInitializing(true);
      setSending(false);
      setLoadingOlder(false);
      setError(null);
      setInitializationError(null);
      setConversation(null);
      setMessages([]);
      setNextCursor(null);
      setProposals([]);
      setFollowUp(null);
      setPending(null);
      setMessage(draftToPreserve?.trim() ?? "");
      setSupportMode(undefined);
      setFollowUpMemoryId(null);
      setFollowUpSyncError(null);
      setNotice(
        draftToPreserve
          ? "已保留刚才的内容，重新连接后可使用新请求发送。"
          : null
      );
      try {
        let activeConversation: Conversation;
        try {
          activeConversation = await getCurrentConversation();
        } catch (caught) {
          if (!isCurrent(generation, accountId)) return;
          if (!(caught instanceof ApiError) || caught.status !== 404) {
            throw caught;
          }
          try {
            activeConversation = await createConversation();
          } catch (createError) {
            if (!isCurrent(generation, accountId)) return;
            if (
              !(createError instanceof ApiError) ||
              createError.status !== 409
            ) {
              throw createError;
            }
            activeConversation = await getCurrentConversation();
          }
        }
        if (!isCurrent(generation, accountId)) return;

        const [history, proposalPage] = await Promise.all([
          listMessages(activeConversation.id),
          listMemoryProposals()
        ]);
        if (!isCurrent(generation, accountId)) return;
        conversationIdRef.current = activeConversation.id;
        scrollToBottomRef.current = "auto";
        setConversation(activeConversation);
        setMessages(history.items);
        setNextCursor(history.next_cursor);
        setProposals(proposalPage.items);

        const saved = loadPendingTurn(accountId, activeConversation.id);
        setPending(saved);
        if (saved) {
          setMessage(saved.message);
          setSupportMode(saved.supportMode);
          setFollowUpMemoryId(saved.followUpMemoryId ?? null);
        } else {
          setMessage(draftToPreserve?.trim() ?? "");
          setSupportMode(undefined);
          setFollowUpMemoryId(null);
        }

        await syncDueFollowUp(generation, accountId, activeConversation.id);
      } catch (caught) {
        if (!isCurrent(generation, accountId)) return;
        setInitializationError(
          errorMessage(caught, "聊天暂时无法加载，请稍后重试。")
        );
      } finally {
        if (isCurrent(generation, accountId)) {
          setInitializing(false);
        }
      }
    },
    [user.id]
  );

  useEffect(() => {
    void initializeConversation();
    return () => {
      generationRef.current += 1;
      conversationIdRef.current = null;
    };
  }, [initializeConversation]);

  useEffect(() => {
    const behavior = scrollToBottomRef.current;
    if (!behavior || loadingHistoryRef.current) return;
    const container = messagesRef.current;
    if (container) {
      container.scrollTo({ top: container.scrollHeight, behavior });
    }
    scrollToBottomRef.current = null;
  }, [messages]);

  async function syncDueFollowUp(
    generation: number,
    accountId: string,
    conversationId: string
  ) {
    if (!isCurrent(generation, accountId, conversationId)) return;
    setSyncingFollowUp(true);
    setFollowUp(null);
    try {
      const storedCandidate = loadFollowUpShowCandidate(
        accountId,
        conversationId
      );
      let memoryId = storedCandidate?.memoryId;
      if (!memoryId) {
        const due = await listDueFollowUps();
        if (!isCurrent(generation, accountId, conversationId)) return;
        if (!due.items[0]) {
          setFollowUpSyncError(null);
          return;
        }
        memoryId = due.items[0].id;
        saveFollowUpShowCandidate(accountId, conversationId, memoryId);
      }
      const shown = await showFollowUp(memoryId);
      if (!isCurrent(generation, accountId, conversationId)) return;
      clearFollowUpShowCandidate(accountId, conversationId);
      setFollowUpSyncError(null);
      setFollowUp(shown);
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      setFollowUp(null);
      if (caught instanceof ApiError && caught.status === 401) return;
      if (!isUnknownFollowUpShowOutcome(caught)) {
        clearFollowUpShowCandidate(accountId, conversationId);
      }
      setFollowUpSyncError("回访暂时同步失败，请稍后重试。");
    } finally {
      if (isCurrent(generation, accountId, conversationId)) {
        setSyncingFollowUp(false);
      }
    }
  }

  function retryFollowUpSync() {
    if (!conversation) return;
    void syncDueFollowUp(
      generationRef.current,
      user.id,
      conversation.id
    );
  }

  async function handleLogout() {
    const generation = generationRef.current;
    const accountId = user.id;
    const conversationId = conversation?.id;
    setLoggingOut(true);
    try {
      await logout();
    } catch (caught) {
      if (isCurrent(generation, accountId, conversationId)) {
        setError(errorMessage(caught, "退出失败，请稍后重试。"));
        setLoggingOut(false);
      }
    } finally {
      clearAuth();
    }
  }

  async function loadOlderMessages() {
    if (!conversation || !nextCursor) return;
    const generation = generationRef.current;
    const accountId = user.id;
    const conversationId = conversation.id;
    setLoadingOlder(true);
    setError(null);
    try {
      const page = await listMessages(conversationId, nextCursor);
      if (!isCurrent(generation, accountId, conversationId)) return;
      const container = messagesRef.current;
      const previousScrollHeight = container?.scrollHeight ?? 0;
      const previousScrollTop = container?.scrollTop ?? 0;
      loadingHistoryRef.current = true;
      setMessages((current) => mergeMessages(page.items, current));
      setNextCursor(page.next_cursor);
      requestAnimationFrame(() => {
        if (!isCurrent(generation, accountId, conversationId)) return;
        const currentContainer = messagesRef.current;
        if (currentContainer) {
          currentContainer.scrollTop =
            previousScrollTop +
            (currentContainer.scrollHeight - previousScrollHeight);
        }
        loadingHistoryRef.current = false;
        setLoadingOlder(false);
      });
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (caught instanceof ApiError && caught.status === 404) {
        const preservedDraft = pending?.message ?? message;
        clearPendingScope(accountId, conversationId);
        setPending(null);
        invalidateGeneration();
        await initializeConversation(preservedDraft);
      } else {
        setError(errorMessage(caught, "更早的消息加载失败，请重试。"));
      }
    } finally {
      if (
        isCurrent(generation, accountId, conversationId) &&
        !loadingHistoryRef.current
      ) {
        setLoadingOlder(false);
      }
    }
  }

  function clearDeterminedPendingTurn(
    accountId: string,
    conversationId: string
  ) {
    clearPendingScope(accountId, conversationId);
    setPending(null);
  }

  function abandonPendingTurn() {
    if (!conversation) return;
    clearDeterminedPendingTurn(user.id, conversation.id);
    setError("已放弃上次未确认的请求。正文仍已保留，可重新发送。");
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void sendTurn();
  }

  async function sendTurn(retryPending?: PendingTurn) {
    if (!conversation || sending) return;
    const generation = generationRef.current;
    const accountId = user.id;
    const conversationId = conversation.id;
    const text = (retryPending?.message ?? message).trim();
    if (!text) return;

    const turn =
      retryPending ??
      savePendingTurn(accountId, conversationId, {
        requestId: crypto.randomUUID(),
        message: text,
        supportMode,
        ...(followUpMemoryId ? { followUpMemoryId } : {}),
        createdAt: new Date().toISOString()
      });
    if (retryPending) {
      savePendingTurn(accountId, conversationId, retryPending);
    }
    setPending(turn);
    setMessage(turn.message);
    setSending(true);
    setError(null);
    setNotice(null);

    try {
      const result = await sendCompanionChat({
        conversation_id: conversationId,
        request_id: turn.requestId,
        message: turn.message,
        ...(turn.supportMode ? { support_mode: turn.supportMode } : {}),
        ...(turn.followUpMemoryId
          ? { follow_up_memory_id: turn.followUpMemoryId }
          : {})
      });
      if (!isCurrent(generation, accountId, conversationId)) return;
      scrollToBottomRef.current = "smooth";
      setMessages((current) =>
        mergeMessages(current, [result.user_message, result.assistant_message])
      );
      setProposals((current) =>
        mergeProposals(current, result.memory_proposals)
      );
      clearPendingScope(accountId, conversationId);
      setPending(null);
      setMessage("");
      setSupportMode(undefined);
      if (turn.followUpMemoryId) {
        setFollowUpMemoryId((current) =>
          current === turn.followUpMemoryId ? null : current
        );
      }
      if (
        turn.followUpMemoryId &&
        followUpRef.current?.id === turn.followUpMemoryId
      ) {
        setFollowUp(null);
      }
      setNotice("云翎回复了你。");
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (isFollowUpInvalidError(caught)) {
        clearDeterminedPendingTurn(accountId, conversationId);
        setFollowUpMemoryId(null);
        setFollowUp(null);
        setError(
          "这次回访已失效。内容已保留，再次发送会使用新的请求。"
        );
      } else if (isConversationInvalidError(caught)) {
        clearPendingScope(accountId, conversationId);
        setPending(null);
        invalidateGeneration();
        await initializeConversation(turn.message);
      } else if (isUnknownChatOutcome(caught)) {
        const detail =
          caught instanceof ApiError && caught.detail === "request_in_progress"
            ? "请求仍在处理中，请稍后使用原请求重试。"
            : "发送结果暂时无法确认，请使用原请求重试，避免重复消息。";
        setError(detail);
      } else {
        clearDeterminedPendingTurn(accountId, conversationId);
        setError(determinedChatErrorMessage(caught));
      }
    } finally {
      if (isCurrent(generation, accountId, conversationId)) {
        setSending(false);
      }
    }
  }

  async function handleDismissFollowUp() {
    if (!followUp || !conversation) return;
    const generation = generationRef.current;
    const accountId = user.id;
    const conversationId = conversation.id;
    const memoryId = followUp.id;
    try {
      await dismissFollowUp(memoryId);
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (followUpMemoryId === memoryId) setFollowUpMemoryId(null);
      setFollowUp(null);
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      setError(errorMessage(caught, "暂时无法忽略这次回访，请重试。"));
    }
  }

  function continueFollowUp() {
    if (!followUp) return;
    setFollowUpMemoryId(followUp.id);
    setNotice("可以接着说说这件事，发送后才会完成本次回访。");
    inputRef.current?.focus();
  }

  function removeProposal(proposalId: string) {
    setProposals((current) =>
      current.filter((proposal) => proposal.id !== proposalId)
    );
  }

  if (initializing && !conversation) {
    return (
      <main className="product-page">
        <section className="product-loading-card" aria-live="polite">
          <div className="product-loading-dot" aria-hidden="true" />
          <p>正在连接云翎并加载对话…</p>
        </section>
      </main>
    );
  }

  if (!conversation && initializationError) {
    return (
      <main className="product-page">
        <section
          className="product-loading-card product-restore-error-card"
          aria-live="polite"
        >
          <p className="product-eyebrow">暂时无法进入陪伴空间</p>
          <p>{initializationError}</p>
          <button
            className="product-primary-button"
            onClick={() => void initializeConversation(message || undefined)}
            type="button"
          >
            重新连接
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="product-chat-page">
      <section className="companion-shell">
        <header className="companion-header">
          <div className="companion-identity">
            <span className="companion-avatar" aria-hidden="true">云</span>
            <div>
              <p className="product-eyebrow">你的陪伴空间</p>
              <h1>{COMPANION_NAME}</h1>
              <p className="companion-disclosure">
                AI 陪伴，不是真人 · 不是心理咨询或紧急服务
              </p>
            </div>
          </div>
          <button
            className="product-secondary-button companion-logout"
            disabled={loggingOut}
            onClick={handleLogout}
            type="button"
          >
            {loggingOut ? "正在退出…" : "退出登录"}
          </button>
        </header>

        <div className="companion-body">
          <aside className="companion-side">
            <div>
              <p className="side-kicker">这一刻，你更希望我</p>
              <div className="support-choices" aria-label="选择本轮陪伴方式">
                {SUPPORT_CHOICES.map((choice) => (
                  <button
                    aria-pressed={supportMode === choice.value}
                    className={supportMode === choice.value ? "selected" : ""}
                    disabled={sending}
                    key={choice.value}
                    onClick={() =>
                      setSupportMode((current) =>
                        current === choice.value ? undefined : choice.value
                      )
                    }
                    type="button"
                  >
                    {choice.label}
                  </button>
                ))}
              </div>
              <p className="side-hint">只影响下一次发送，选中后可再次点击取消。</p>
            </div>

            {followUpSyncError ? (
              <div className="follow-up-sync-error" role="status">
                <p>{followUpSyncError}</p>
                <button
                  disabled={syncingFollowUp}
                  onClick={retryFollowUpSync}
                  type="button"
                >
                  {syncingFollowUp ? "正在同步…" : "重新同步回访"}
                </button>
              </div>
            ) : null}

            {followUp ? (
              <article className="follow-up-card">
                <p className="card-label">云翎想起了你提过的事</p>
                <p>{followUp.content}</p>
                <div className="card-actions">
                  <button onClick={continueFollowUp} type="button">继续聊</button>
                  <button onClick={handleDismissFollowUp} type="button">先忽略</button>
                </div>
              </article>
            ) : null}
          </aside>

          <div className="conversation-panel">
            <div
              className="product-message-list"
              ref={messagesRef}
              aria-label="与云翎的消息"
              aria-busy={loadingOlder}
              aria-live="polite"
              aria-relevant="additions"
              role="log"
            >
              {nextCursor ? (
                <button
                  className="load-older-button"
                  disabled={loadingOlder}
                  onClick={loadOlderMessages}
                  type="button"
                >
                  {loadingOlder ? "正在加载…" : "加载更早消息"}
                </button>
              ) : null}
              {!messages.length ? (
                <div className="conversation-empty">
                  <span aria-hidden="true">☾</span>
                  <h2>还没有消息</h2>
                  <p>不必想好怎么开口。从今天发生的一件小事说起就好。</p>
                </div>
              ) : (
                messages.map((item) => (
                  <MessageBubble key={item.id} message={item} />
                ))
              )}
              {proposals.map((proposal) => (
                <ProposalCard
                  accountId={user.id}
                  conversationId={conversation?.id ?? ""}
                  generation={generationRef.current}
                  isCurrent={isCurrent}
                  key={`${generationRef.current}:${proposal.id}`}
                  proposal={proposal}
                  onRemove={() => removeProposal(proposal.id)}
                  onError={setError}
                />
              ))}
            </div>

            <div className="conversation-status" aria-live="polite">
              {pending ? (
                <div className="pending-turn-banner">
                  <div>
                    <strong>上次发送结果尚未确认</strong>
                    <span>为避免重复，系统保留了原请求。</span>
                  </div>
                  <div className="pending-turn-actions">
                    <button
                      disabled={sending}
                      onClick={() => sendTurn(pending)}
                      type="button"
                    >
                      使用原请求重试
                    </button>
                    <button
                      disabled={sending}
                      onClick={abandonPendingTurn}
                      type="button"
                    >
                      放弃本次并新建请求
                    </button>
                  </div>
                </div>
              ) : null}
              {error ? <p className="product-error">{error}</p> : null}
              {notice ? <p className="product-notice">{notice}</p> : null}
              {sending ? <p className="sending-note">云翎正在回应你…</p> : null}
            </div>

            <form className="product-composer" onSubmit={handleSubmit}>
              {followUpMemoryId ? (
                <p className="follow-up-context">正在继续上次回访的话题</p>
              ) : null}
              <textarea
                aria-label="给云翎发消息"
                disabled={sending}
                maxLength={4000}
                onChange={(event) => setMessage(event.target.value)}
                placeholder="想说什么都可以，我在听…"
                ref={inputRef}
                rows={3}
                value={message}
              />
              <div className="composer-footer">
                <span>{message.trim().length}/4000</span>
                <button
                  className="product-primary-button"
                  disabled={!message.trim() || sending || Boolean(pending)}
                  type="submit"
                >
                  {sending ? "发送中…" : "发送"}
                </button>
              </div>
            </form>
          </div>
        </div>
      </section>
    </main>
  );
}

function MessageBubble({ message }: { message: ProductMessage }) {
  const isUser = message.role === "user";
  return (
    <article className={`product-message ${isUser ? "from-user" : "from-companion"}`}>
      <div className="product-message-meta">
        <strong>{isUser ? "你" : COMPANION_NAME}</strong>
        <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
      </div>
      <p>{message.content}</p>
    </article>
  );
}

function ProposalCard({
  proposal,
  onRemove,
  onError,
  generation,
  accountId,
  conversationId,
  isCurrent
}: {
  proposal: MemoryProposal;
  onRemove: () => void;
  onError: (message: string) => void;
  generation: number;
  accountId: string;
  conversationId: string;
  isCurrent: (
    generation: number,
    accountId: string,
    conversationId?: string
  ) => boolean;
}) {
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
      onRemove();
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (
        caught instanceof ApiError &&
        caught.status === 422 &&
        caught.detail === "sensitive_memory_content"
      ) {
        onError("这条内容较敏感，不能保存为长期记忆。你仍然可以继续聊天。");
      } else {
        onError(errorMessage(caught, "记忆操作失败，请稍后重试。"));
      }
    } finally {
      if (isCurrent(generation, accountId, conversationId)) {
        setSaving(false);
      }
    }
  }

  return (
    <article className="memory-proposal-card">
      <p className="card-label">云翎想先问问你</p>
      <p className="proposal-reason">为什么建议记住：{proposal.reason_code}</p>
      {editing ? (
        <div className="proposal-edit-fields">
          <label>
            想记住的内容
            <input
              maxLength={1000}
              onChange={(event) => setContent(event.target.value)}
              value={content}
            />
          </label>
          <label>
            可选回访时间
            <input
              onChange={(event) => setFollowUpAt(event.target.value)}
              type="datetime-local"
              value={followUpAt}
            />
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
        <button
          disabled={saving}
          onClick={() => act(() => approveMemoryProposal(proposal.id))}
          type="button"
        >
          记住
        </button>
        {editing ? (
          <button
            disabled={saving || !content.trim()}
            onClick={() =>
              act(() =>
                editMemoryProposal(proposal.id, {
                  content: content.trim(),
                  follow_up_at: followUpAt
                    ? new Date(followUpAt).toISOString()
                    : null
                })
              )
            }
            type="button"
          >
            确认修改
          </button>
        ) : (
          <button disabled={saving} onClick={() => setEditing(true)} type="button">
            修改后记住
          </button>
        )}
        <button
          disabled={saving}
          onClick={() => act(() => rejectMemoryProposal(proposal.id))}
          type="button"
        >
          不记
        </button>
      </div>
    </article>
  );
}

function mergeMessages(
  first: ProductMessage[],
  second: ProductMessage[]
): ProductMessage[] {
  const seen = new Set<string>();
  return [...first, ...second].filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
}

function mergeProposals(
  current: MemoryProposal[],
  incoming: MemoryProposal[]
): MemoryProposal[] {
  const byId = new Map(current.map((item) => [item.id, item]));
  incoming.forEach((item) => byId.set(item.id, item));
  return [...byId.values()];
}

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function isFollowUpInvalidError(caught: unknown): caught is ApiError {
  return (
    caught instanceof ApiError &&
    (caught.detail === "follow_up_not_found" ||
      caught.detail === "follow_up_unavailable")
  );
}

function isConversationInvalidError(caught: unknown): caught is ApiError {
  return (
    caught instanceof ApiError &&
    (caught.detail === "conversation_not_found" ||
      caught.detail === "conversation_unavailable")
  );
}

function isUnknownChatOutcome(caught: unknown): boolean {
  if (caught instanceof ApiError) {
    return (
      caught.status === 0 || caught.detail === "request_in_progress"
    );
  }
  return (
    caught instanceof Error &&
    (caught.name === "TypeError" ||
      caught.message.includes("网络连接失败") ||
      caught.message === "Failed to fetch")
  );
}

function isUnknownFollowUpShowOutcome(caught: unknown): boolean {
  if (caught instanceof ApiError) {
    return caught.status === 0;
  }
  return (
    caught instanceof Error &&
    (caught.name === "TypeError" ||
      caught.message.includes("网络连接失败") ||
      caught.message === "Failed to fetch")
  );
}

function determinedChatErrorMessage(caught: unknown): string {
  if (!(caught instanceof ApiError)) {
    return "这次发送未成功。正文已保留，再次发送会使用新的请求。";
  }
  if (caught.status === 422) {
    return "消息内容未通过校验。正文已保留，请调整后重新发送。";
  }
  if (caught.status === 403) {
    return "当前账户暂时不能发送。正文已保留，请检查账户状态。";
  }
  if (caught.status === 429) {
    return "发送过于频繁。正文已保留，请稍后使用新请求发送。";
  }
  return "服务已明确返回发送失败。正文已保留，再次发送会使用新的请求。";
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date(value));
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
