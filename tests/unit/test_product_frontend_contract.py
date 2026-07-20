from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "web" / "src"


def source(relative_path: str) -> str:
    return (WEB_SRC / relative_path).read_text(encoding="utf-8")


def test_auth_store_uses_session_storage_only() -> None:
    auth_store = source("stores/authStore.ts")

    assert "sessionStorage" in auth_store
    assert "localStorage" not in auth_store
    assert "access_token" in auth_store
    assert "useSyncExternalStore" in auth_store


def test_api_client_adds_bearer_and_clears_authentication_on_401() -> None:
    client = source("api/client.ts")

    assert "VITE_API_BASE_URL" in client
    assert "Authorization" in client
    assert "Bearer" in client
    assert "response.status === 401" in client
    assert "clearAuth()" in client
    assert "response.status === 204" in client
    assert "class ApiError" in client
    assert "readonly status" in client
    assert "readonly detail" in client


def test_api_client_translates_fetch_failures_into_a_stable_chinese_error() -> None:
    client = source("api/client.ts")

    assert "try {" in client
    assert "await fetch" in client
    assert "catch {" in client
    assert "网络连接失败，请检查网络后重试。" in client


def test_product_auth_api_uses_shared_client_for_required_endpoints() -> None:
    auth_api = source("api/authApi.ts")

    assert auth_api.count("apiRequest") >= 6
    for endpoint in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/me",
        "/api/v1/onboarding",
    ):
        assert endpoint in auth_api


def test_register_page_requires_adult_and_policy_acknowledgements() -> None:
    register_page = source("pages/RegisterPage.tsx")

    assert "adult_confirmed" in register_page
    assert "terms_version" in register_page
    assert "privacy_version" in register_page
    assert "我已年满18周岁" in register_page
    assert "我同意服务条款和隐私政策" in register_page
    assert "minLength={10}" in register_page


def test_onboarding_page_discloses_ai_and_has_exactly_three_preferences() -> None:
    onboarding_page = source("pages/OnboardingPage.tsx")

    assert "AI陪伴，不是真人" in onboarding_page
    assert "不是心理咨询或紧急服务" in onboarding_page
    assert "ai_disclosure_acknowledged" in onboarding_page
    assert onboarding_page.count('value: "listen"') == 1
    assert onboarding_page.count('value: "comfort"') == 1
    assert onboarding_page.count('value: "problem_solve"') == 1


def test_companion_api_uses_fixed_companion_and_required_product_endpoints() -> None:
    companion_api = source("api/companionApi.ts")

    assert 'COMPANION_ID = "character_001"' in companion_api
    assert 'COMPANION_NAME = "云翎"' in companion_api
    assert companion_api.count("apiRequest") >= 12
    for endpoint in (
        "/api/v1/conversations/current",
        "/api/v1/conversations",
        "/messages",
        "/api/v1/chat",
        "/api/v1/memory-proposals",
        "/approve",
        "/reject",
        "/api/v1/memories",
        "/api/v1/follow-ups/due",
        "/show",
        "/dismiss",
    ):
        assert endpoint in companion_api
    assert 'limit: "50"' in companion_api
    assert "before" in companion_api


def test_pending_turn_store_is_session_scoped_and_never_uses_local_storage() -> None:
    store = source("stores/productChatStore.ts")

    assert "sessionStorage" in store
    assert "localStorage" not in store
    assert "accountId" in store
    assert "conversationId" in store
    assert "requestId" in store
    assert "followUpMemoryId" in store
    assert "createdAt" in store
    assert "UUID_PATTERN" in store
    assert "SUPPORT_MODES" in store
    assert "Date.parse" in store
    assert "message.length > 4000" in store
    assert "pending.accountId !== accountId" in store
    assert "pending.conversationId !== conversationId" in store
    for operation in (
        "savePendingTurn",
        "loadPendingTurn",
        "clearPendingScope",
        "saveFollowUpShowCandidate",
        "loadFollowUpShowCandidate",
        "clearFollowUpShowCandidate",
        "clearAllProductChatState",
    ):
        assert f"function {operation}" in store
    assert "SHOW_CANDIDATE_PREFIX" in store
    assert "candidate.accountId !== accountId" in store
    assert "candidate.conversationId !== conversationId" in store
    assert "UUID_PATTERN.test(candidate.memoryId)" in store


def test_auth_lifecycle_clears_pending_turns() -> None:
    auth_store = source("stores/authStore.ts")

    assert 'from "./productChatStore"' in auth_store
    assert auth_store.count("clearAllProductChatState()") >= 3
    assert "state.user?.id" in auth_store
    assert "state.user.id !== auth.user.id" in auth_store
    set_user_start = auth_store.index("export function setAuthUser")
    set_user_end = auth_store.index("export function clearAuth")
    set_user = auth_store[set_user_start:set_user_end]
    assert "state.user?.id && state.user.id !== user.id" in set_user
    assert set_user.index("clearAllProductChatState()") < set_user.index(
        "state = { ...state, user }"
    )


def test_product_home_is_a_fixed_chinese_companion_chat() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "云翎" in product_home
    assert "AI 陪伴，不是真人" in product_home
    assert "不是心理咨询或紧急服务" in product_home
    assert "退出登录" in product_home
    assert "还没有消息" in product_home
    assert "加载更早消息" in product_home
    assert "上次发送结果尚未确认" in product_home
    assert "使用原请求重试" in product_home
    assert "记住" in product_home
    assert "修改后记住" in product_home
    assert "不记" in product_home
    assert "继续聊" in product_home
    assert "先忽略" in product_home
    assert "datetime-local" in product_home
    assert "window.prompt" not in product_home
    assert "账户基础已就绪，消费端陪伴聊天将在下一阶段接入" not in product_home
    for label in ("听我说说", "安慰我一下", "陪我理一理"):
        assert label in product_home
    for developer_component in (
        "ChatPage",
        "HarnessPage",
        "Trace",
        "RAG",
        "音色克隆",
    ):
        assert developer_component not in product_home


def test_memory_proposal_editor_matches_backend_content_limit() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    proposal_card = product_home[product_home.index("function ProposalCard") :]
    assert "maxLength={500}" in proposal_card
    assert "maxLength={1000}" not in proposal_card


def test_product_chat_preserves_request_id_until_outcome_is_known() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "crypto.randomUUID()" in product_home
    assert "retryPending" in product_home
    assert "turn.requestId" in product_home
    assert "request_in_progress" in product_home
    assert "isUnknownChatOutcome(caught)" in product_home
    assert 'caught.detail === "request_in_progress"' in product_home
    assert "caught.status === 0" in product_home
    assert "clearDeterminedPendingTurn" in product_home
    assert "放弃本次并新建请求" in product_home
    assert "conversation_unavailable" in product_home
    assert "follow_up_unavailable" in product_home
    assert "savePendingTurn" in product_home
    assert "clearPendingScope" in product_home


def test_product_chat_distinguishes_follow_up_errors_from_conversation_errors() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "isFollowUpInvalidError(caught)" in product_home
    assert "isConversationInvalidError(caught)" in product_home
    assert '"follow_up_not_found"' in product_home
    assert '"follow_up_unavailable"' in product_home
    assert '"conversation_not_found"' in product_home
    assert '"conversation_unavailable"' in product_home
    assert "setFollowUpMemoryId(null)" in product_home
    assert "setFollowUp(null)" in product_home
    assert "clearPendingScope(accountId, conversationId)" in product_home
    assert "再次发送会使用新的请求" in product_home
    assert "if (saved)" in product_home
    assert "else {" in product_home


def test_product_chat_guards_async_state_by_generation_and_identity() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "const generationRef = useRef(0)" in product_home
    assert "const accountIdRef = useRef(user.id)" in product_home
    assert "const conversationIdRef = useRef<string | null>(null)" in product_home
    assert "function isCurrent(" in product_home
    assert "generation === generationRef.current" in product_home
    assert "accountId === accountIdRef.current" in product_home
    assert "conversationId === conversationIdRef.current" in product_home
    assert "const generation = generationRef.current" in product_home
    assert "const accountId = user.id" in product_home
    assert "const conversationId = conversation.id" in product_home
    assert product_home.count("if (!isCurrent(") >= 6
    assert product_home.count("generationRef.current += 1") >= 2
    assert "const generation = ++generationRef.current" in product_home
    logout_start = product_home.index("async function handleLogout")
    logout_end = product_home.index("async function loadOlderMessages")
    logout_flow = product_home[logout_start:logout_end]
    assert "const generation = generationRef.current" in logout_flow
    assert "if (isCurrent(" in logout_flow
    assert "finally {\n      clearAuth();" in logout_flow
    assert "async function handleSubmit" not in product_home
    assert "generation={generationRef.current}" in product_home
    proposal_start = product_home.index("function ProposalCard")
    proposal_end = product_home.index("function mergeMessages")
    proposal_flow = product_home[proposal_start:proposal_end]
    assert "if (!isCurrent(generation, accountId, conversationId)) return" in (
        proposal_flow
    )


def test_initialize_clears_old_view_before_await_and_preserves_only_explicit_draft() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    start = product_home.index("const initializeConversation")
    first_await = product_home.index("await getCurrentConversation()", start)
    setup = product_home[start:first_await]
    assert "draftToPreserve?: string" in setup
    for reset in (
        "setConversation(null)",
        "setMessages([])",
        "setProposals([])",
        "setFollowUp(null)",
        "setPending(null)",
        "conversationIdRef.current = null",
        "setInitializing(true)",
    ):
        assert reset in setup
    assert "setMessage(draftToPreserve?.trim() ?? \"\")" in setup
    assert "initializeConversation(turn.message)" in product_home
    assert "initializeConversation()" in product_home


def test_initialization_failure_has_a_retryable_error_card() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "initializationError" in product_home
    assert "聊天暂时无法加载，请稍后重试。" in product_home
    assert "重新连接" in product_home
    assert "void initializeConversation()" in product_home
    assert "!conversation && initializationError" in product_home


def test_chat_success_only_clears_the_follow_up_that_was_sent() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    success_start = product_home.index("const result = await sendCompanionChat")
    success_end = product_home.index("} catch (caught)", success_start)
    success_flow = product_home[success_start:success_end]
    assert "turn.followUpMemoryId" in success_flow
    assert "followUpRef.current?.id === turn.followUpMemoryId" in success_flow
    assert "setFollowUp(null)" in success_flow


def test_due_follow_up_is_rendered_only_after_show_succeeds() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    sync_start = product_home.index("async function syncDueFollowUp")
    sync_end = product_home.index("async function handleLogout")
    sync_flow = product_home[sync_start:sync_end]
    assert "await listDueFollowUps()" in sync_flow
    load_candidate = sync_flow.index("loadFollowUpShowCandidate")
    due_request = sync_flow.index("await listDueFollowUps()")
    assert load_candidate < due_request
    save_candidate = sync_flow.index("saveFollowUpShowCandidate")
    show_index = sync_flow.index("await showFollowUp")
    assert save_candidate < show_index
    clear_candidate = sync_flow.index("clearFollowUpShowCandidate", show_index)
    clear_error_index = sync_flow.index("setFollowUpSyncError(null)", show_index)
    render_state_index = sync_flow.index("setFollowUp(shown)", show_index)
    assert show_index < clear_candidate < clear_error_index < render_state_index
    request_start = sync_flow.index("setSyncingFollowUp(true)")
    due_request = sync_flow.index("await listDueFollowUps()")
    assert "setFollowUpSyncError(null)" not in sync_flow[request_start:due_request]
    assert "setFollowUp(null)" in sync_flow
    assert "setFollowUpSyncError(null)" in sync_flow
    assert "caught.status === 401" in sync_flow
    assert "回访暂时同步失败，请稍后重试。" in product_home
    assert "重新同步回访" in product_home
    assert "retryFollowUpSync" in product_home
    assert "followUpSyncError ? (" in product_home
    assert "followUp ? (" in product_home
    assert "followUpMemoryId" in product_home
    assert "inputRef.current?.focus()" in product_home
    assert "isUnknownFollowUpShowOutcome(caught)" in product_home


def test_history_invalidation_preserves_pending_or_current_draft() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    history_start = product_home.index("async function loadOlderMessages")
    history_end = product_home.index("function clearDeterminedPendingTurn")
    history_flow = product_home[history_start:history_end]
    assert "const preservedDraft = pending?.message ?? message" in history_flow
    clear_scope = history_flow.index("clearPendingScope")
    preserve = history_flow.index("const preservedDraft")
    reinitialize = history_flow.index("initializeConversation(preservedDraft)")
    assert preserve < clear_scope < reinitialize


def test_product_chat_handles_conversation_invalidation_and_memory_sensitivity() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "caught.status === 404" in product_home
    assert "clearPendingScope" in product_home
    assert "sensitive_memory_content" in product_home
    assert "这条内容较敏感" in product_home


def test_history_prepend_preserves_scroll_anchor_and_does_not_force_bottom() -> None:
    product_home = source("pages/ProductHomePage.tsx")

    assert "previousScrollHeight" in product_home
    assert "previousScrollTop" in product_home
    assert "requestAnimationFrame" in product_home
    assert "scrollHeight - previousScrollHeight" in product_home
    assert "scrollToBottomRef" in product_home
    assert "loadingHistoryRef" in product_home
    assert 'role="log"' in product_home
    assert 'aria-live="polite"' in product_home
    assert 'aria-relevant="additions"' in product_home
    assert "aria-busy={loadingOlder}" in product_home


def test_product_types_and_mobile_viewport_are_closed_and_safe() -> None:
    types = source("types.ts")
    styles = source("styles.css")

    product_message_start = types.index("export type ProductMessage")
    product_message_end = types.index("export type MessagePage")
    assert '| string' not in types[product_message_start:product_message_end]
    follow_up_start = types.index("export type FollowUpStatus")
    follow_up_end = types.index("export type Memory =")
    assert "| string" not in types[follow_up_start:follow_up_end]
    assert "100dvh" in styles
    assert "safe-area-inset" in styles
    mobile_start = styles.rindex("@media (max-width: 720px)")
    assert "min-height: 0" in styles[mobile_start:]


def test_app_defaults_to_product_and_gates_existing_developer_pages() -> None:
    app = source("App.tsx")

    assert 'useState<AppView>("product")' in app
    assert 'VITE_DEVELOPER_UI_ENABLED === "true"' in app
    assert "开发调试" in app
    assert 'import ChatPage from "./pages/ChatPage"' in app
    assert 'import HarnessPage from "./pages/HarnessPage"' in app
    assert "LoginPage" in app
    assert "RegisterPage" in app
    assert "OnboardingPage" in app
    assert "ProductHomePage" in app
    assert "key={auth.user.id}" in app


def test_app_does_not_trust_cached_user_when_session_refresh_fails() -> None:
    app = source("App.tsx")
    styles = source("styles.css")

    assert "restoreError" in app
    assert "getAccessToken()" in app
    assert "账户状态恢复失败" in app
    assert "重新连接" in app
    assert "setRestoreAttempt" in app
    assert "product-restore-error-card" in app
    assert ".product-restore-error-card" in styles
