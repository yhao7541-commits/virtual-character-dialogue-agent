# AI 陪伴体验升级 Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为正式消费端增加可命名的通用 AI 陪伴者、可恢复 FIFO 连续发送，并完成“星夜低语”深浅主题视觉升级。

**Architecture:** 后端继续以 `character_001` 作为稳定数据标识，在用户记录上保存展示名，并用独立 user-role JSON 消息向 LLM 传递。前端以 `sessionStorage` 持久化的作用域发件箱串行调度 `/chat`，结果不明时只通过专用 reconciliation 接口解锁队首。视觉层使用 OKLCH 语义 token、`system | light | dark` 主题状态和响应式消费端 shell，不改写旧开发页面。

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Pydantic, React 19, TypeScript, Vitest, React Testing Library, jsdom, CSS/OKLCH, Pytest.

---

### Task 1: 角色名数据模型、迁移与共享校验

**Files:**
- Create: `alembic/versions/20260721_0003_companion_name.py`
- Create: `app/companion/names.py`
- Create: `tests/fixtures/companion_name_vectors.json`
- Create: `web/src/utils/companionName.ts`
- Modify: `web/package.json`
- Modify: `web/package-lock.json`
- Modify: `web/vite.config.ts`
- Create: `web/src/test/setup.ts`
- Modify: `app/db/models.py`
- Test: `tests/unit/test_companion_names.py`
- Test: `web/src/utils/companionName.test.ts`
- Test: `tests/integration/test_database_migration.py`

- [ ] **Step 1: Write failing name-vector and migration tests**

From `web`, first run `npm install --save-dev vitest jsdom @testing-library/react @testing-library/jest-dom @testing-library/user-event @playwright/test` and add the `test` script/jsdom setup so all later frontend RED/GREEN commands are executable.

Create one JSON vector fixture shared by Pytest and Vitest, covering ASCII, Chinese, ordinary emoji, combining characters, ZWJ, full-width characters and invisible/control characters. Cover NFKC + trim, 1–20 Unicode code points, Cc/Cf rejection, blank rejection, ordinary emoji acceptance, completed-onboarding backfill to `陪伴者`, incomplete-user `NULL`, fresh post-migration insert, and downgrade/upgrade. The TS validator must count with `Array.from(normalized).length` and expose the same normalized result/error semantics used by onboarding, rename and outbox restoration.

- [ ] **Step 2: Run tests to verify RED**

Run backend from repo root: `.\.venv\Scripts\python.exe -m pytest tests\unit\test_companion_names.py tests\integration\test_database_migration.py -q`; run frontend from `web`: `npm test -- --run src/utils/companionName.test.ts`.
Expected: FAIL because the column and normalizer do not exist.

- [ ] **Step 3: Add the minimal model, normalizer and migration**

Implement `normalize_companion_name(value: str) -> str` with `unicodedata.normalize("NFKC", value).strip()`, `len(normalized)` code-point bounds, and `unicodedata.category(char) in {"Cc", "Cf"}` rejection. Implement matching `normalizeCompanionName`/`validateCompanionName` in TypeScript with `String.prototype.normalize("NFKC")`, trim, `Array.from`, and Unicode property escapes for Cc/Cf. Add nullable `User.companion_name: String(40)`; migration backfills only rows with both preference and disclosure timestamp.

- [ ] **Step 4: Run tests to verify GREEN**

Run the Task 1 command; expected PASS.

### Task 2: Onboarding and rename API

**Files:**
- Modify: `app/api/v1/schemas.py`
- Modify: `app/api/v1/me.py`
- Modify: `app/auth/service.py`
- Modify: `app/companion/chat_service.py`
- Modify: `web/src/types.ts`
- Modify: `web/src/api/authApi.ts`
- Modify: `web/src/api/companionApi.ts`
- Test: `tests/unit/test_auth_service.py`
- Test: `tests/integration/test_v1_account_api.py`

- [ ] **Step 1: Write failing API/service tests**

Assert registration returns `companion_name: null`; onboarding requires a valid name and writes name/preference/disclosure atomically; `onboarding_complete` also requires name; `PATCH /api/v1/me/companion-profile` is authenticated, owner-scoped, normalized, rejects invalid names and returns `UserResponse`.

Also create a partial user with preference/disclosure but `companion_name=NULL` and assert `/chat` returns `403 onboarding_required` before prompt construction or generation.

- [ ] **Step 2: Run tests to verify RED**

Run: `.\.venv\Scripts\python.exe -m pytest tests\unit\test_auth_service.py tests\integration\test_v1_account_api.py -q`
Expected: FAIL on missing fields and route.

- [ ] **Step 3: Implement the request/response contracts**

Add `companion_name` to `OnboardingRequest` and `UserResponse`, create `CompanionProfileRequest`, pass the normalized name through `AuthService.complete_onboarding`, and add `AuthService.update_companion_name`. Extend `ChatService._valid_user` so preference + disclosure + valid non-null name are all required. Extend TS `AuthUser`/onboarding types and API clients without changing ownership inputs.

- [ ] **Step 4: Run tests to verify GREEN**

Run the Task 2 command; expected PASS.

### Task 3: Generic persona and untrusted display-name prompt data

**Files:**
- Modify: `app/characters/profiles/character_001.json`
- Modify: `app/companion/constants.py`
- Modify: `app/companion/prompts.py`
- Modify: `app/companion/chat_service.py`
- Test: `tests/unit/test_companion_prompts.py`
- Test: `tests/unit/test_chat_service.py`
- Test: `tests/unit/test_prompt_builder.py`
- Test: `tests/unit/test_orchestrator_context.py`
- Test: `tests/unit/test_orchestrator_product_generation.py`
- Test: `tests/unit/test_orchestrator_basic_chat.py`
- Test: `tests/unit/test_rag_graph_integration.py`
- Test: `tests/unit/test_character_profile_contract.py`

- [ ] **Step 1: Write failing prompt structure tests**

Assert the fixed profile uses a generic non-personal required `name` value and has no fixed personal name/age/location/profession/history; system text has no raw custom name or `云翎`; the second message is parseable `{"type":"companion_display_name","value":"..."}` in a `HumanMessage`; memories/follow-up/history/current input retain their order. Add a malicious instruction-like short name case.

- [ ] **Step 2: Run tests to verify RED**

Run: `.\.venv\Scripts\python.exe -m pytest tests\unit\test_companion_prompts.py tests\unit\test_chat_service.py tests\unit\test_prompt_builder.py tests\unit\test_orchestrator_context.py tests\unit\test_orchestrator_product_generation.py tests\unit\test_orchestrator_basic_chat.py tests\unit\test_rag_graph_integration.py tests\unit\test_character_profile_contract.py -q`
Expected: FAIL because the persona and context still use the fixed name.

- [ ] **Step 3: Implement generic persona injection**

Add `companion_name` to `CompanionTurnContext`; load the latest user row inside `_load_context`; make the system message describe the next data object as untrusted display-only data; append the JSON name `HumanMessage` immediately after system. Keep `COMPANION_ID` unchanged. The companion-core branch intentionally makes the shared `character_001` profile generic; update every affected legacy prompt/orchestrator/RAG contract test in this task so Task 3 reaches a real GREEN instead of deferring known regressions.

- [ ] **Step 4: Run tests to verify GREEN**

Run the Task 3 command; expected PASS.

### Task 4: Read-only chat reconciliation contract

**Files:**
- Modify: `app/api/v1/schemas.py`
- Modify: `app/api/v1/chat.py`
- Modify: `app/companion/chat_service.py`
- Modify: `web/src/types.ts`
- Modify: `web/src/api/companionApi.ts`
- Test: `tests/unit/test_chat_service.py`
- Test: `tests/integration/test_v1_companion_chat_api.py`

- [ ] **Step 1: Write failing service and endpoint tests**

Cover owner-hidden 404, path/body ID mismatch, fingerprint conflict, `not_found`, non-stale `in_progress` with retry seconds, stale CAS to `failed/request_abandoned`, persisted failed codes, and succeeded full-result replay. Assert reconciliation never invokes the generator.

Add real FastAPI + temporary SQLite fault-injection cases for: committed response lost then succeeded reconciliation with exactly one generator call and one user/assistant pair; provider failure; persistence failure with successful failed-state write; failed-state-write interruption remaining `in_progress` until server timeout CAS; conversation 404 rebuild ordering; invalid follow-up retry uniqueness; and three sequential turns seeing previously committed context. Assert database rows, request statuses and generator call counts, not only HTTP text.

- [ ] **Step 2: Run tests to verify RED**

Run: `.\.venv\Scripts\python.exe -m pytest tests\unit\test_chat_service.py tests\integration\test_v1_companion_chat_api.py -q`
Expected: FAIL because `reconcile` and its schema/route are absent.

- [ ] **Step 3: Implement reconciliation**

Add a discriminated response model and `ChatService.reconcile(...)` that reuses `request_fingerprint`, filters by authenticated `user_id`, performs stale CAS using the existing timeout semantics, calls `_result_from_request` only for succeeded rows, and never calls `chat()` or generation. Add `POST /api/v1/chat-requests/{request_id}/reconcile`.

- [ ] **Step 4: Run tests to verify GREEN**

Run the Task 4 command; expected PASS.

### Task 5: Frontend test harness, validated outbox and FIFO scheduler

**Files:**
- Create: `web/src/stores/productChatOutbox.ts`
- Create: `web/src/hooks/useCompanionOutbox.ts`
- Modify: `web/src/api/client.ts`
- Modify: `web/src/api/companionApi.ts`
- Modify: `web/src/types.ts`
- Replace: `web/src/stores/productChatStore.ts` pending-turn portions while preserving follow-up candidate storage
- Test: `web/src/stores/productChatOutbox.test.ts`
- Test: `web/src/hooks/useCompanionOutbox.test.tsx`

**Working directory for every npm command in this task:** `web`

- [ ] **Step 1: Add failing pure-store tests using the Task 1 harness**

Test scope validation, corrupt-data deletion, max 20, persist-before-display, `sending -> unknown` recovery, and account cleanup.

- [ ] **Step 2: Run store tests to verify RED**

Run: `npm test -- --run src/stores/productChatOutbox.test.ts`
Expected: FAIL because the outbox module is absent.

- [ ] **Step 3: Implement the minimal outbox state machine**

Use the specified `OutboxTurn`; key by account + conversation; validate UUID/message/mode/follow-up/date/status; expose enqueue, head transition, replace/remove, retry with new ID only from `failed`, abandon only `queued|failed`, and scoped/all cleanup.

- [ ] **Step 4: Write failing scheduler tests**

Test optimistic enqueue + editable composer callback, three-turn FIFO, exactly one in-flight fetch under remount/effect repetition, 200 merge then next dispatch, unknown classification, and every reconciliation union branch. In particular assert `not_found` resends `/chat` with the byte-equivalent payload and same request ID; `in_progress` backs off; `failed` is the only state that enables a new-ID retry; `succeeded` replays without generation; `request_id_conflict` stops automatic processing, clears unsafe IDs from the scope, and preserves every message body for explicit confirmation. Also cover 401 clear, conversation recreation, and follow-up invalid handling. Add logout/account-switch teardown tests: dispose the old registry scope, then resolve its in-flight promise and prove the late result cannot write UI/sessionStorage, dispatch the old queue, or affect the newly authenticated account. Validate optional restored `companionNameAtDispatch` with the shared frontend name validator and discard corrupt records.

- [ ] **Step 5: Implement the scheduler and run GREEN**

Use a module-level account/conversation scheduler registry with generation ownership so React StrictMode or component remounts reuse/handoff the same active operation and cannot start a second `/chat` generation request. A remount changes the UI subscriber but not the registry's in-flight promise; reload-restored `sending` is first persisted as `unknown` and reconciled. Expose explicit scope disposal used by logout/account deletion/account switch; disposal increments generation, removes subscribers/timers and prevents late promise continuations from mutating state. Persist `sending` before fetch. Map only trusted JSON status/detail pairs to terminal behavior; route transport/abort/parse/408/429/5xx to `unknown`; resolve unknown only through reconciliation. Implement the exact `not_found`, `in_progress`, `failed`, `succeeded`, and corrupt-conflict transitions tested above. Run: `npm test -- --run`; expected PASS.

### Task 6: Theme runtime and accessible shared product shell

**Files:**
- Modify: `web/index.html`
- Modify: `web/src/main.tsx`
- Create: `web/src/stores/themeStore.ts`
- Create: `web/src/components/ThemeProvider.tsx`
- Create: `web/src/components/ThemeControl.tsx`
- Create: `web/src/components/ProductShell.tsx`
- Create: `web/src/components/ProductNavigation.tsx`
- Modify: `web/src/styles.css`
- Test: `web/src/stores/themeStore.test.ts`
- Test: `web/src/components/ProductNavigation.test.tsx`
- Test: `web/src/styles/contrast.test.ts`

**Working directory for every npm command in this task:** `web`

- [ ] **Step 1: Write failing theme and navigation tests**

Cover invalid storage fallback, live system preference, manual override, prepaint `data-theme`, three theme choices, mobile native dialog Escape/focus return, and 44px target hooks. Parse the declared OKLCH tokens and automatically verify every spec pair: text/bg, text/surface-1, muted/surface-1, on-primary/primary, danger/danger-surface, warning/warning-surface and focus-ring/adjacent backgrounds.

- [ ] **Step 2: Run tests to verify RED**

Run: `npm test -- --run src/stores/themeStore.test.ts src/components/ProductNavigation.test.tsx src/styles/contrast.test.ts`
Expected: FAIL because the modules are absent.

- [ ] **Step 3: Implement theme/shell and tokens**

Add the synchronous allowlisted prepaint script; implement `system | light | dark`; define the approved OKLCH semantic tokens for both themes plus focus/danger/warning surfaces. Build 224px sidebar, 72px rail, and <=720px 56px topbar/dialog navigation with reduced-motion rules.

- [ ] **Step 4: Run tests to verify GREEN**

Run the Task 6 test command plus `npm run build`; expected PASS.

### Task 7: Redesign auth, onboarding and chat experience

**Files:**
- Modify: `web/src/pages/LoginPage.tsx`
- Modify: `web/src/pages/RegisterPage.tsx`
- Modify: `web/src/pages/OnboardingPage.tsx`
- Modify: `web/src/pages/ProductHomePage.tsx`
- Create: `web/src/components/CompanionWaitingBubble.tsx`
- Create: `web/src/components/CompanionNameEditor.tsx`
- Create: `web/src/components/MemoryProposalList.tsx`
- Create: `web/src/components/FollowUpCard.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/styles.css`
- Test: `web/src/pages/OnboardingPage.test.tsx`
- Test: `web/src/pages/ProductHomePage.test.tsx`
- Test: `tests/unit/test_product_frontend_contract.py`

**Working directory for every npm command in this task:** `web`

- [ ] **Step 1: Write failing interaction tests**

Assert name-required onboarding with live preview; inline rename retains input on error; send instantly displays the user bubble, clears and keeps composer enabled; waiting bubble snapshots dispatch name and announces once; later turns show queued; memory/follow-up actions still call existing APIs; developer UI remains hidden by default.

- [ ] **Step 2: Run tests to verify RED**

Run: `npm test -- --run src/pages/OnboardingPage.test.tsx src/pages/ProductHomePage.test.tsx`
Expected: FAIL on missing controls and optimistic behavior.

- [ ] **Step 3: Implement the consumer screens**

Replace fixed `云翎` copy with `user.companion_name`; wire the outbox hook into the chat page; render optimistic, queued, sending, unknown and failed states; keep memory/follow-up behavior intact. Apply the “星夜低语” asymmetric auth layout, clear onboarding page and message-first chat shell. Do not alter old Chat/RAG/Harness/voice components.

- [ ] **Step 4: Run tests and build to verify GREEN**

Run: `npm test -- --run && npm run build`; expected PASS.

### Task 8: Cross-layer regression and visual QA

**Files:**
- Modify only files required by failures directly caused by Tasks 1–7
- Create: `web/scripts/capture-product-matrix.mjs`
- Create: `artifacts/visual-qa/.gitkeep`
- Update: `docs/superpowers/plans/2026-07-21-companion-experience-upgrade.md` checkbox status

- [x] **Step 1: Run backend quality gates**

Run serially: `.\.venv\Scripts\python.exe -m pytest -q`; then `.\.venv\Scripts\python.exe -m ruff check app harness tests alembic`; then `.\.venv\Scripts\python.exe -c "from pathlib import Path; from harness.runners.run_all import run_all; run_all(report_path=Path('artifacts/harness/companion-experience-upgrade.json'))"`.
Expected: Pytest/Ruff full PASS; Harness failures are exactly `memory:memory_001`, `rag:rag_001`, `skill_routing:skill_001`, `skill_routing:skill_002` and no others.

- [x] **Step 2: Run frontend quality gates**

Working directory: `web`. Run: `npm test -- --run`; then `npm run build`.
Expected: Vitest, TypeScript and Vite build all PASS.

- [x] **Step 3: Run migration roundtrip**

Use the named integration test as the executable migration proof: `.\.venv\Scripts\python.exe -m pytest tests\integration\test_database_migration.py -q`. The test must create a temporary `DATABASE_URL`, upgrade only to `20260719_0002`, seed one completed and one incomplete user, upgrade to head and assert `陪伴者`/`NULL`, downgrade to `20260719_0002` and assert the column is absent, re-upgrade and assert the same backfill semantics, then insert a fresh un-onboarded user and assert `NULL`.

- [x] **Step 4: Perform visual/accessibility QA**

Start FastAPI and Vite locally with deterministic fixture data. From `web`, run `npx playwright install chromium` for the dependency already locked in Task 1, then run `node scripts/capture-product-matrix.mjs`; the script must produce repeatable PNGs below the repository-root `artifacts/visual-qa/<viewport>/<theme>/<state>.png` for light/dark at 390x844, 768x1024 and 1440x900 across auth, onboarding, empty, waiting, queued, failed, rename, memory and follow-up states. The script uses Playwright `page.route('**/api/v1/**', ...)` to fulfill deterministic auth/user/conversation/message/memory/follow-up/chat/reconciliation fixtures, seeds the existing auth storage contract before navigation, and selects visual state through intercepted responses plus user interactions—no production test-only endpoint. Resolve output with `path.resolve(import.meta.dirname, '../../artifacts/visual-qa', ...)`. Inspect the matrix and verify keyboard focus, dialog focus containment/return, long names/messages, safe areas, reduced motion and no theme flash.

- [ ] **Step 5: Review, commit and push only scoped changes**

Inspect `git diff --check`, `git status --short`, verified remote/branch, and staged names. Commit implementation in coherent increments. Push `codex/companion-core` and update the existing draft PR only because this task already has explicit user authorization; re-check that the remote and draft PR still exist before doing so.
