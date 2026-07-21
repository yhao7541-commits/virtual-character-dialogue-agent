import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent
} from "react";

import { logout } from "../api/authApi";
import {
  createConversation,
  dismissFollowUp,
  getCurrentConversation,
  listDueFollowUps,
  listMemoryProposals,
  listMessages,
  showFollowUp
} from "../api/companionApi";
import { ApiError } from "../api/client";
import { CompanionNameEditor } from "../components/CompanionNameEditor";
import { CompanionWaitingBubble } from "../components/CompanionWaitingBubble";
import { FollowUpCard } from "../components/FollowUpCard";
import { MemoryProposalList } from "../components/MemoryProposalList";
import { ProductNavigation } from "../components/ProductNavigation";
import { ProductShell } from "../components/ProductShell";
import { useCompanionOutbox } from "../hooks/useCompanionOutbox";
import type { CompanionOutboxError } from "../hooks/companionOutboxScheduler";
import type { OutboxTurn } from "../stores/productChatOutbox";
import { clearAuth, setAuthUser } from "../stores/authStore";
import {
  clearFollowUpShowCandidate,
  loadFollowUpShowCandidate,
  saveFollowUpShowCandidate
} from "../stores/productChatStore";
import type {
  AuthUser,
  CompanionChatResponse,
  Conversation,
  Memory,
  MemoryProposal,
  ProductMessage,
  SupportPreference
} from "../types";

const SUPPORT_CHOICES: Array<{ label: string; value: SupportPreference }> = [
  { label: "听我说说", value: "listen" },
  { label: "安慰我一下", value: "comfort" },
  { label: "陪我理一理", value: "problem_solve" }
];

type ProductHomePageProps = { user: AuthUser };

export default function ProductHomePage({ user }: ProductHomePageProps) {
  const [currentUser, setCurrentUser] = useState(user);
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<ProductMessage[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [proposals, setProposals] = useState<MemoryProposal[]>([]);
  const [followUp, setFollowUp] = useState<Memory | null>(null);
  const [followUpMemoryId, setFollowUpMemoryId] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [supportMode, setSupportMode] = useState<SupportPreference>();
  const [initializing, setInitializing] = useState(true);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [initializationError, setInitializationError] = useState<string | null>(null);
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
  accountIdRef.current = currentUser.id;
  followUpRef.current = followUp;

  useEffect(() => setCurrentUser(user), [user]);

  function isCurrent(generation: number, accountId: string, conversationId?: string) {
    return generation === generationRef.current &&
      accountId === accountIdRef.current &&
      (conversationId === undefined || conversationId === conversationIdRef.current);
  }

  const syncDueFollowUp = useCallback(async (
    generation: number,
    accountId: string,
    conversationId: string
  ) => {
    if (!isCurrent(generation, accountId, conversationId)) return;
    setSyncingFollowUp(true);
    setFollowUp(null);
    try {
      const storedCandidate = loadFollowUpShowCandidate(accountId, conversationId);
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
      if (isCurrent(generation, accountId, conversationId)) setSyncingFollowUp(false);
    }
  }, []);

  const initializeConversation = useCallback(async (draftToPreserve?: string) => {
    const generation = ++generationRef.current;
    const accountId = user.id;
    conversationIdRef.current = null;
    scrollToBottomRef.current = null;
    loadingHistoryRef.current = false;
    setInitializing(true);
    setLoadingOlder(false);
    setError(null);
    setInitializationError(null);
    setConversation(null);
    setMessages([]);
    setNextCursor(null);
    setProposals([]);
    setFollowUp(null);
    setMessage(draftToPreserve ?? "");
    setFollowUpSyncError(null);
    try {
      let activeConversation: Conversation;
      try {
        activeConversation = await getCurrentConversation();
      } catch (caught) {
        if (!isCurrent(generation, accountId)) return;
        if (!(caught instanceof ApiError) || caught.status !== 404) throw caught;
        try {
          activeConversation = await createConversation();
        } catch (createError) {
          if (!(createError instanceof ApiError) || createError.status !== 409) throw createError;
          activeConversation = await getCurrentConversation();
        }
      }
      if (!isCurrent(generation, accountId)) return;
      conversationIdRef.current = activeConversation.id;
      const [history, proposalPage] = await Promise.all([
        listMessages(activeConversation.id),
        listMemoryProposals()
      ]);
      if (!isCurrent(generation, accountId, activeConversation.id)) return;
      scrollToBottomRef.current = "auto";
      setConversation(activeConversation);
      setMessages(history.items);
      setNextCursor(history.next_cursor);
      setProposals(proposalPage.items);
      await syncDueFollowUp(generation, accountId, activeConversation.id);
    } catch (caught) {
      if (isCurrent(generation, accountId)) {
        setInitializationError(errorMessage(caught, "聊天暂时无法加载，请稍后重试。"));
      }
    } finally {
      if (isCurrent(generation, accountId)) setInitializing(false);
    }
  }, [syncDueFollowUp, user.id]);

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
    if (container?.scrollTo) container.scrollTo({ top: container.scrollHeight, behavior });
    scrollToBottomRef.current = null;
  }, [messages]);

  async function adoptConversationScope(conversationId: string) {
    const generation = ++generationRef.current;
    const accountId = currentUser.id;
    conversationIdRef.current = conversationId;
    setConversation((current) => current ? { ...current, id: conversationId } : current);
    setMessages([]);
    setNextCursor(null);
    setProposals([]);
    setFollowUp(null);
    setNotice("对话已恢复，保留的消息会按原顺序继续发送。");
    try {
      const [history, proposalPage] = await Promise.all([
        listMessages(conversationId),
        listMemoryProposals()
      ]);
      if (!isCurrent(generation, accountId, conversationId)) return;
      setMessages((current) => mergeMessages(history.items, current));
      setNextCursor(history.next_cursor);
      setProposals((current) => mergeProposals(current, proposalPage.items));
      await syncDueFollowUp(generation, accountId, conversationId);
    } catch (caught) {
      if (isCurrent(generation, accountId, conversationId)) {
        setError(errorMessage(caught, "新对话暂时无法加载，请稍后重试。"));
      }
    }
  }

  async function loadOlderMessages() {
    if (!conversation || !nextCursor) return;
    const generation = generationRef.current;
    const accountId = currentUser.id;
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
          currentContainer.scrollTop = previousScrollTop +
            (currentContainer.scrollHeight - previousScrollHeight);
        }
        loadingHistoryRef.current = false;
        setLoadingOlder(false);
      });
    } catch (caught) {
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (caught instanceof ApiError && caught.status === 404) {
        await initializeConversation(message);
      } else {
        setError(errorMessage(caught, "更早的消息加载失败，请重试。"));
      }
    } finally {
      if (isCurrent(generation, accountId, conversationId) && !loadingHistoryRef.current) {
        setLoadingOlder(false);
      }
    }
  }

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
    } finally {
      clearAuth();
    }
  }

  async function handleDismissFollowUp() {
    if (!followUp || !conversation) return;
    const generation = generationRef.current;
    const accountId = currentUser.id;
    const conversationId = conversation.id;
    try {
      await dismissFollowUp(followUp.id);
      if (!isCurrent(generation, accountId, conversationId)) return;
      if (followUpMemoryId === followUp.id) setFollowUpMemoryId(null);
      setFollowUp(null);
    } catch (caught) {
      if (isCurrent(generation, accountId, conversationId)) {
        setError(errorMessage(caught, "暂时无法忽略这次回访，请重试。"));
      }
    }
  }

  function applyResult(result: CompanionChatResponse, turn?: OutboxTurn) {
    scrollToBottomRef.current = "smooth";
    setMessages((current) => mergeMessages(current, [result.user_message, result.assistant_message]));
    setProposals((current) => mergeProposals(current, result.memory_proposals));
    if (turn?.followUpMemoryId && followUpRef.current?.id === turn.followUpMemoryId) {
      setFollowUp(null);
    }
    setNotice(`${currentUser.companion_name}回复了你。`);
  }

  if (initializing && !conversation) return <LoadingState text="正在连接你的陪伴者并加载对话…" />;
  if (!conversation && initializationError) {
    return (
      <LoadingState
        error={initializationError}
        onRetry={() => void initializeConversation(message || undefined)}
        text="暂时无法进入陪伴空间"
      />
    );
  }
  if (!conversation) return null;

  const companionName = currentUser.companion_name ?? "你的陪伴者";
  return (
    <ProductShell
      navigation={<ProductNavigation currentItem="companion" onNavigate={() => setNotice("这个入口还在准备中。")} />}
    >
      <div className="companion-experience">
        <header className="companion-header">
          <div className="companion-identity">
            <span className="companion-avatar" aria-hidden="true">{Array.from(companionName)[0]}</span>
            <div>
              <CompanionNameEditor user={currentUser} onSaved={setCurrentUser} />
              <p className="companion-presence"><span aria-hidden="true" /> AI · 在线陪伴</p>
              <p className="companion-disclosure">AI 陪伴，不是真人 · 不是心理咨询或紧急服务</p>
            </div>
          </div>
          <button className="secondary-button companion-logout" disabled={loggingOut} onClick={() => void handleLogout()} type="button">
            {loggingOut ? "正在退出…" : "退出登录"}
          </button>
        </header>

        <section className="companion-support" aria-label="选择下一条消息的陪伴方式">
          <span>这一刻，你更希望我</span>
          <div className="support-choices">
            {SUPPORT_CHOICES.map((choice) => (
              <button
                aria-pressed={supportMode === choice.value}
                className={supportMode === choice.value ? "selected" : ""}
                key={choice.value}
                onClick={() => setSupportMode((current) => current === choice.value ? undefined : choice.value)}
                type="button"
              >
                {choice.label}
              </button>
            ))}
          </div>
          <small>只影响下一次发送，发送后可重新选择。</small>
        </section>

        {followUpSyncError ? (
          <div className="follow-up-sync-error" role="status">
            <p>{followUpSyncError}</p>
            <button disabled={syncingFollowUp} onClick={() => void syncDueFollowUp(generationRef.current, currentUser.id, conversation.id)} type="button">
              {syncingFollowUp ? "正在同步…" : "重新同步回访"}
            </button>
          </div>
        ) : null}
        {followUp ? (
          <FollowUpCard
            companionName={companionName}
            followUp={followUp}
            onContinue={() => {
              setFollowUpMemoryId(followUp.id);
              setNotice("可以接着说说这件事，消息送达后会完成本次回访。");
              inputRef.current?.focus();
            }}
            onDismiss={() => void handleDismissFollowUp()}
          />
        ) : null}

        <ConversationExperience
          companionName={companionName}
          conversation={conversation}
          currentUser={currentUser}
          error={error}
          followUpMemoryId={followUpMemoryId}
          generation={generationRef.current}
          inputRef={inputRef}
          isCurrent={isCurrent}
          loadOlderMessages={() => void loadOlderMessages()}
          loadingOlder={loadingOlder}
          message={message}
          messages={messages}
          messagesRef={messagesRef}
          nextCursor={nextCursor}
          notice={notice}
          onResult={applyResult}
          onFollowUpInvalid={() => {
            setFollowUp(null);
            setFollowUpMemoryId(null);
          }}
          onScopeMigrated={(conversationId) => void adoptConversationScope(conversationId)}
          proposals={proposals}
          setError={setError}
          setFollowUpMemoryId={setFollowUpMemoryId}
          setMessage={setMessage}
          setNotice={setNotice}
          setProposals={setProposals}
          setSupportMode={setSupportMode}
          supportMode={supportMode}
        />
      </div>
    </ProductShell>
  );
}

type ConversationExperienceProps = {
  companionName: string;
  conversation: Conversation;
  currentUser: AuthUser;
  messages: ProductMessage[];
  proposals: MemoryProposal[];
  nextCursor: string | null;
  loadingOlder: boolean;
  message: string;
  supportMode?: SupportPreference;
  followUpMemoryId: string | null;
  error: string | null;
  notice: string | null;
  generation: number;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  messagesRef: React.RefObject<HTMLDivElement | null>;
  isCurrent: (generation: number, accountId: string, conversationId?: string) => boolean;
  loadOlderMessages: () => void;
  onResult: (result: CompanionChatResponse, turn?: OutboxTurn) => void;
  onFollowUpInvalid: () => void;
  onScopeMigrated: (conversationId: string) => void;
  setMessage: (value: string) => void;
  setSupportMode: (value: SupportPreference | undefined) => void;
  setFollowUpMemoryId: (value: string | null) => void;
  setError: (value: string | null) => void;
  setNotice: (value: string | null) => void;
  setProposals: React.Dispatch<React.SetStateAction<MemoryProposal[]>>;
};

function ConversationExperience(props: ConversationExperienceProps) {
  const [officialRequestIds, setOfficialRequestIds] = useState<Set<string>>(() => new Set());
  const [recoveryConfirmations, setRecoveryConfirmations] = useState<{
    identity: string;
    indexes: Set<number>;
  }>(() => ({ identity: "", indexes: new Set() }));
  const [outboxNoticeError, setOutboxNoticeError] = useState<string | null>(null);
  const turnsRef = useRef<readonly OutboxTurn[]>([]);
  const outbox = useCompanionOutbox({
    accountId: props.currentUser.id,
    conversationId: props.conversation.id,
    companionName: props.companionName,
    onResult: (result) => {
      const turn = turnsRef.current.find((candidate) => candidate.requestId === result.request_id);
      setOfficialRequestIds((current) => new Set(current).add(result.request_id));
      setOutboxNoticeError(null);
      props.onResult(result, turn);
    },
    onRebuildConversation: () => props.setNotice("正在重建对话，所有正文都已安全保留。"),
    onScopeMigrated: (scope) => props.onScopeMigrated(scope.conversationId),
    onUnauthorized: () => clearAuth(),
    onError: (outboxError) => handleOutboxError(outboxError, props.currentUser)
  });
  turnsRef.current = outbox.turns;
  const recoveryDraftIdentity = outbox.recoveryDrafts
    .map((draft) => [
      draft.reason,
      draft.createdAt,
      draft.message,
      draft.supportMode ?? "",
      draft.followUpMemoryId ?? ""
    ].join("\u0000"))
    .join("\u0001");
  const recoveryIdentity = [
    props.currentUser.id,
    props.conversation.id,
    recoveryDraftIdentity
  ].join("\u0002");
  const confirmedRecoveryIndexes = recoveryConfirmations.identity === recoveryIdentity
    ? recoveryConfirmations.indexes
    : new Set<number>();

  useEffect(() => {
    if (!outbox.turns.length) return;
    const container = props.messagesRef.current;
    if (container?.scrollTo) container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [outbox.turns.length, props.messagesRef]);

  useEffect(() => {
    const activeRequestIds = new Set(outbox.turns.map((turn) => turn.requestId));
    setOfficialRequestIds((current) => {
      const retained = [...current].filter((requestId) => activeRequestIds.has(requestId));
      return retained.length === current.size ? current : new Set(retained);
    });
  }, [outbox.turns]);

  useEffect(() => {
    if (!outbox.error) setOutboxNoticeError(null);
  }, [outbox.error]);

  function handleOutboxError(outboxError: CompanionOutboxError, user: AuthUser) {
    if (outboxError.action === "complete_onboarding") {
      setAuthUser({ ...user, onboarding_complete: false });
      return;
    }
    if (outboxError.action === "confirm_without_follow_up") {
      props.onFollowUpInvalid();
    }
    setOutboxNoticeError(outboxErrorMessage(outboxError.code));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = props.message.trim();
    if (!text) return;
    try {
      outbox.enqueue({
        message: text,
        ...(props.supportMode ? { supportMode: props.supportMode } : {}),
        ...(props.followUpMemoryId ? { followUpMemoryId: props.followUpMemoryId } : {})
      });
      props.setMessage("");
      props.setSupportMode(undefined);
      props.setFollowUpMemoryId(null);
      props.setError(null);
      setOutboxNoticeError(null);
      props.setNotice(null);
      window.setTimeout(() => props.inputRef.current?.focus(), 0);
    } catch (caught) {
      props.setError(enqueueErrorMessage(caught));
    }
  }

  function confirmRecovery(index: number) {
    const nextConfirmed = new Set(confirmedRecoveryIndexes).add(index);
    if (nextConfirmed.size < outbox.recoveryDrafts.length) {
      setRecoveryConfirmations({
        identity: recoveryIdentity,
        indexes: nextConfirmed
      });
      return;
    }
    try {
      outbox.recoverDrafts();
      setRecoveryConfirmations({
        identity: recoveryIdentity,
        indexes: new Set()
      });
      props.setError(null);
      setOutboxNoticeError(null);
    } catch (caught) {
      props.setError(recoveryErrorMessage(caught));
    }
  }

  const visibleTurns = outbox.turns.filter((turn) => !officialRequestIds.has(turn.requestId));
  return (
    <div className="conversation-panel">
      <div
        aria-busy={props.loadingOlder}
        aria-label={`与${props.companionName}的消息`}
        aria-live="polite"
        aria-relevant="additions"
        className="product-message-list"
        ref={props.messagesRef}
        role="log"
      >
        {props.nextCursor ? (
          <button className="load-older-button" disabled={props.loadingOlder} onClick={props.loadOlderMessages} type="button">
            {props.loadingOlder ? "正在加载…" : "加载更早消息"}
          </button>
        ) : null}
        {!props.messages.length && !visibleTurns.length ? (
          <div className="conversation-empty">
            <span aria-hidden="true">☾</span>
            <h2>还没有消息</h2>
            <p>不必想好怎么开口。从今天发生的一件小事说起就好。</p>
          </div>
        ) : null}
        {props.messages.map((item) => (
          <MessageBubble companionName={props.companionName} key={item.id} message={item} />
        ))}
        {visibleTurns.map((turn) => (
          <OptimisticTurn
            companionName={props.companionName}
            error={outbox.error}
            key={turn.requestId}
            onAbandon={() => outbox.abandon(turn.requestId)}
            onReconcile={() => void outbox.reconcileNow()}
            onRetry={() => outbox.retryFailed(turn.requestId)}
            turn={turn}
          />
        ))}
        {outbox.recoveryDrafts.map((draft, index) => (
          <article className="recovery-draft" key={`${draft.createdAt}:${index}`}>
            <strong>这段正文需要你确认后再发送</strong>
            <p>{draft.message}</p>
            <button
              disabled={confirmedRecoveryIndexes.has(index)}
              onClick={() => confirmRecovery(index)}
              type="button"
            >
              {outbox.recoveryDrafts.length === 1
                ? "确认并重新排队"
                : confirmedRecoveryIndexes.has(index)
                  ? "已确认，等待其余正文"
                  : "确认保留这段正文"}
            </button>
          </article>
        ))}
        <MemoryProposalList
          accountId={props.currentUser.id}
          companionName={props.companionName}
          conversationId={props.conversation.id}
          generation={props.generation}
          isCurrent={props.isCurrent}
          onError={(value) => props.setError(value || null)}
          onRemove={(proposalId) => props.setProposals((current) => current.filter((item) => item.id !== proposalId))}
          proposals={props.proposals}
        />
      </div>

      <div aria-live="polite" className="conversation-status">
        {props.error ? <p className="product-error">{props.error}</p> : null}
        {outboxNoticeError ? <p className="product-error">{outboxNoticeError}</p> : null}
        {props.notice ? <p className="product-notice">{props.notice}</p> : null}
      </div>

      <form className="product-composer" onSubmit={submit}>
        {props.followUpMemoryId ? <p className="follow-up-context">正在继续上次回访的话题</p> : null}
        <textarea
          aria-label={`给${props.companionName}发消息`}
          maxLength={4000}
          onChange={(event) => props.setMessage(event.target.value)}
          placeholder="想说什么都可以，我在听…"
          ref={props.inputRef}
          rows={3}
          value={props.message}
        />
        <div className="composer-footer">
          <span>{props.message.trim().length}/4000</span>
          <button className="primary-button" disabled={!props.message.trim()} type="submit">发送</button>
        </div>
      </form>
    </div>
  );
}

function OptimisticTurn({
  turn,
  companionName,
  error,
  onRetry,
  onAbandon,
  onReconcile
}: {
  turn: OutboxTurn;
  companionName: string;
  error: CompanionOutboxError | null;
  onRetry: () => void;
  onAbandon: () => void;
  onReconcile: () => void;
}) {
  return (
    <div className="optimistic-turn">
      <article className="product-message from-user">
        <div className="product-message-meta">
          <strong>你</strong>
          <time dateTime={turn.createdAt}>{formatTime(turn.createdAt)}</time>
        </div>
        <p>{turn.message}</p>
        {turn.status === "queued" ? <small className="turn-state">排队中</small> : null}
      </article>
      {turn.status === "sending" ? (
        <CompanionWaitingBubble companionName={turn.companionNameAtDispatch ?? companionName} />
      ) : null}
      {turn.status === "unknown" ? (
        <div className="turn-resolution unknown-turn" role="status">
          <p>正在确认上一条消息是否已送达</p>
          <button onClick={onReconcile} type="button">手动重新确认</button>
        </div>
      ) : null}
      {turn.status === "failed" ? (
        <div className="turn-resolution failed-turn" role="alert">
          <p>{outboxErrorMessage(error?.code ?? "send_failed")}</p>
          <div>
            <button onClick={onRetry} type="button">使用新请求重试</button>
            <button onClick={onAbandon} type="button">放弃这条消息</button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function MessageBubble({ message, companionName }: { message: ProductMessage; companionName: string }) {
  const isUser = message.role === "user";
  return (
    <article className={`product-message ${isUser ? "from-user" : "from-companion"}`}>
      <div className="product-message-meta">
        <strong>{isUser ? "你" : companionName}</strong>
        <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
      </div>
      <p>{message.content}</p>
    </article>
  );
}

function LoadingState({ text, error, onRetry }: { text: string; error?: string; onRetry?: () => void }) {
  return (
    <main className="product-page">
      <section aria-live="polite" className="product-loading-card">
        <p>{text}</p>
        {error ? <p className="product-error">{error}</p> : null}
        {onRetry ? <button className="product-primary-button" onClick={onRetry} type="button">重新连接</button> : null}
      </section>
    </main>
  );
}

function mergeMessages(first: ProductMessage[], second: ProductMessage[]) {
  const seen = new Set<string>();
  return [...first, ...second].filter((item) => !seen.has(item.id) && Boolean(seen.add(item.id)));
}

function mergeProposals(current: MemoryProposal[], incoming: MemoryProposal[]) {
  const byId = new Map(current.map((item) => [item.id, item]));
  incoming.forEach((item) => byId.set(item.id, item));
  return [...byId.values()];
}

function enqueueErrorMessage(caught: unknown) {
  const message = caught instanceof Error ? caught.message : "";
  if (message.includes("cannot exceed")) {
    return "发送队列已满（最多 20 条），请等待已有消息送达或处理失败消息后再试。";
  }
  if (message.includes("Recovery drafts")) return "请先确认需要恢复的正文。";
  return "消息未能安全保存，正文仍在输入框中，请重试。";
}

function recoveryErrorMessage(caught: unknown) {
  const message = caught instanceof Error ? caught.message : "";
  if (message.includes("unique request ids")) {
    return "恢复队列暂时没有足够空间，原文仍已保留，请处理现有消息后重试。";
  }
  return "恢复正文未能安全重新排队，原文仍已保留，请重试。";
}

function outboxErrorMessage(code: string) {
  const messages: Record<string, string> = {
    validation_failed: "消息内容未通过校验",
    follow_up_not_found: "这次回访已失效，可以不带回访关联重新发送。",
    follow_up_unavailable: "这次回访已失效，可以不带回访关联重新发送。",
    request_abandoned: "服务已确认这条请求没有完成。",
    invalid_companion_name: "请先完成角色名字设置。",
    unknown_outcome: "发送结果暂时无法确认。"
  };
  return messages[code] ?? "这条消息发送失败，请重试或放弃。";
}

function errorMessage(caught: unknown, fallback: string) {
  return caught instanceof Error ? caught.message : fallback;
}

function isUnknownFollowUpShowOutcome(caught: unknown) {
  if (caught instanceof ApiError) return caught.status === 0;
  return caught instanceof Error &&
    (caught.name === "TypeError" || caught.message.includes("网络连接失败") || caught.message === "Failed to fetch");
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}
