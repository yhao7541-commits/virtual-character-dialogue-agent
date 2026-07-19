# Progress

## 2026-07-19 - Multi-user Product Foundation Complete

- Tasks 0-8 are complete: reproducible bootstrap, product configuration and dependencies, database/migrations, authentication service, authenticated account APIs, account-owned conversation isolation, environment-gated developer routes, the Chinese authenticated product frontend, documentation, and final foundation verification.
- Task 7 keeps the existing chat and Harness pages available only behind `VITE_DEVELOPER_UI_ENABLED=true`; the default product flow is registration, login, AI disclosure/support-preference onboarding, and the product home.
- Final verification passed for the implemented foundation: the focused product-foundation suite reported `112 passed` with one existing `StarletteDeprecationWarning`; the full suite reported `404 passed` with the same existing warning; Ruff reported `All checks passed`; and the Vite production build passed.
- Harness exited `0` at score `0.16666666666666666`, but this is not an all-cases pass: the known failures remain `memory:memory_001`, `rag:rag_001`, `skill_routing:skill_001`, and `skill_routing:skill_002`.
- A fresh SQLite database upgraded to Alembic current `20260717_0001 (head)`. `git ls-files` returned no sensitive-path matches, and the verification database under `/data/` was ignored.
- The consumer API still has no `/api/v1/chat`. Existing `/api/chat` remains a local developer route, and Phase 10 companion-experience work remains pending.

## 2026-07-19 - Account Authentication Service

- Completed Task 3 test-first: password/token tests first failed because `app.auth` did not exist, then passed after the minimal pwdlib Argon2 and opaque SHA-256-hashed session-token utilities.
- Authentication-service tests first failed because `app.auth.service` did not exist, then passed after the minimal short-transaction service implemented registration gates, normalized duplicate protection, login/session lifecycle, onboarding, and current-password account deletion.
- Security review found a login timing-enumeration path. A regression test first observed only one password verification across active, missing, and deleted account failures; all three now perform one Argon2 verification by using a fixed dummy hash for non-active accounts.
- Registration persists adult/terms/privacy consent, an Argon2 password hash, and only the session-token SHA-256 hash. This task adds no entitlement, API, schema, or migration work.
- Verification passed: targeted authentication tests `14 passed`, full Pytest `333 passed` with one existing Starlette/httpx deprecation warning, Ruff passed, Harness exited `0` at the established deterministic score `0.16666666666666666`, and the frontend production build passed.

## 2026-07-19 - Commercial Product Configuration

- Completed Task 1 test-first: the four new product configuration tests first failed on the missing fields, environment mapping, and validation, then passed after the minimal implementation.
- Added SQLAlchemy, Alembic, and pwdlib/Argon2 runtime dependency ranges; synchronized `requirements-dev.lock` to the verified environment's complete 59-line `pip freeze`.
- A fresh ignored `data/lock-check-venv` installed only from `requirements-dev.lock` and imported Alembic `1.18.5`, pwdlib `0.3.0`, and SQLAlchemy `2.0.51`.
- Verification passed: targeted configuration tests `7 passed`, full Pytest `296 passed`, Ruff passed, Harness exited `0` at the established deterministic score `0.16666666666666666`, and the frontend production build passed.
- Closed the Task 1 specification-review gap test-first: direct `Settings(session_ttl_hours=0/-1)` validation first failed in two parameter cases, then passed after `validate_settings()` gained the shared positive-TTL guard; targeted new and existing configuration tests passed `9` cases.
- Isolated Task 1 product-configuration tests from any working-directory `.env` by passing an explicit missing file under `tmp_path`; targeted configuration tests passed `9` cases and full Pytest passed `298` cases.

## 2026-07-19 - Product Database Foundation

- Completed Task 2 test-first with SQLAlchemy models for the four scoped business tables, SQLite foreign-key enforcement, the cross-dialect partial unique active-conversation index, and an explicit Alembic migration.
- Closed the Task 2 specification-review P1 test-first: Alembic metadata comparison first reported exactly five `modify_default` differences for the migrated `created_at`/`updated_at` columns, then passed after the ORM metadata gained matching `CURRENT_TIMESTAMP` server defaults while retaining Python UTC defaults and the client-side `updated_at` hook.
- Closed the percent-encoded database URL review gap test-first: a real Alembic upgrade first failed when ConfigParser interpreted `%40` as invalid interpolation, then upgraded the exact `%40` SQLite target after environment URLs were escaped only while writing Alembic configuration.
- Closed the SQLite timezone round-trip review gap test-first: reloaded session timestamps first lost `tzinfo`, then remained comparable UTC-aware values after all ORM timestamp columns adopted the cross-dialect `UTCDateTime` type. Alembic metadata comparison remained empty and PostgreSQL DDL compiled every UTC column as `TIMESTAMP WITH TIME ZONE`.
- Verification passed: model and migration tests `21 passed`, full Pytest `319 passed` with one existing Starlette/httpx deprecation warning, Ruff passed, Harness exited `0` at the established deterministic score `0.16666666666666666`, and the frontend production build passed.

## 2026-07-17 - Companion Commercialization MVP

- User approved proceeding from product-gap analysis to implementation.
- Loaded the planning-with-files and writing-plans workflows.
- Restored the existing planning history instead of replacing the completed original-MVP record.
- Added phases 7-13 for design, baseline/version control, multi-user foundation, companion experience, safety/UX, monetization/analytics, and production-readiness verification.
- Current phase: write and review the design/spec and implementation plan before changing application code.
- Repository discovery confirmed that `.gitignore` is currently missing; `rg.exe` is installed but cannot execute in this environment, so PowerShell discovery will be used.
- Mapped current API, orchestrator, graph, memory, safety, and frontend boundaries. The implementation will preserve the existing Agent orchestration and introduce product services around it instead of replacing the whole stack.
- Wrote the commercial AI companion MVP design at `docs/superpowers/specs/2026-07-17-commercial-ai-companion-mvp-design.md`, decomposed into four independently verifiable subprojects.
- First independent spec review found blocking ambiguity in conversation recovery, entitlement units, risk ownership, follow-up state, sensitive-memory handling, metric definitions, and account/onboarding lifecycle.
- Revised the spec with explicit state transitions, default pilot allowances, one-shot follow-ups, a no-storage sensitive-memory rule, authoritative input-risk ownership, reproducible reporting definitions, and account lifecycle endpoints.
- Second spec review found remaining ambiguity in output-safety replacement billing/persistence, idempotent response recovery after network failure, and the evidence source for critical safety misses.
- Revised the spec again: unsafe provider output is discarded; deterministic replacements consume the reserved unit; `chat_requests` links idempotency keys to persisted responses; and restricted human safety reviews supply the miss numerator and reviewed denominator.
- Third and final automated spec review found one contradictory billing sentence. Corrected it so critical input-safety responses are free while output-safety replacements consume the reserved unit, and persisted `response_source` for retry reconstruction.
- Translated the complete commercial AI companion MVP specification into Chinese while preserving code identifiers, API paths, state enums, commands, data models, and previously reviewed behavior.
- Completed three Chinese-spec review passes. Standardized prose terminology, clarified allowance-unit wording and revisit analytics terminology, and received final review status `通过` with no remaining issues.
- User explicitly approved starting implementation. Began the writing-plans workflow for the first independently testable subproject: safe repository bootstrap, database/authentication foundation, and multi-user conversation isolation.
- First plan review found blocking issues in known Harness baseline handling, staged secret scanning, fresh-worktree dependency setup, SQLite directory creation, destructive migration verification, missing session-expiry/account-deletion tests, and loss of local developer UI access.
- Revised the plan to preserve the known Harness baseline, scan staged filenames without printing secrets, bootstrap Windows dependencies in the worktree, use disposable migration databases, add PostgreSQL DDL compilation and active-conversation constraints, test session expiry/current-password deletion, and retain developer pages behind `VITE_DEVELOPER_UI_ENABLED`.
- Foundation implementation plan passed independent review. Started Task 0 by adding `.gitignore` rules for secrets, runtime user data, audio/voice artifacts, databases, caches, dependencies, builds, and project-local worktrees.
- Initialized Git at the project root and confirmed representative secret/runtime/dependency paths are ignored while `.env.example` and source packages remain trackable.
- The first parallel baseline attempt was invalid because Pytest and Harness share file-backed runtime data. Stopped only the exact Harness processes launched by this run and switched all stateful verification to serial execution.
- Serial `python -m pytest tests -q` completed with `6 failed, 284 passed`. Root-cause review found one character-response compatibility regression and five stale test assertions from earlier synchronous RAG/memory or voice-label behavior; no application fix has been applied yet.
- Repaired the character API to omit absent optional descriptions and updated stale contracts to exercise current LLM-tool RAG, post-reply memory scheduling, and visible voice-upload copy. Targeted verification passed `13 tests`; targeted Ruff passed.
- Full serial verification passed: Pytest `290 passed`, Ruff passed, Harness exited `0`, and the frontend production build passed. Recorded Harness score `0.5` with `rag:rag_001`, `skill_routing:skill_001`, and `skill_routing:skill_002` as the explicit mock-path baseline.
- Corrected `.gitignore` root anchoring after staging review found that `memory/` would also exclude the real `app/memory/` source package.
- Staging review caught TypeScript build metadata and emitted Vite config artifacts; added targeted ignore rules and retained `web/vite.config.ts` as the source of truth.
- Secret-shaped matches were limited to `.env.example` placeholders and an isolated non-`sk-` test fixture that does not equal the local `.env` key. No real local credential is staged. The initial full diff also exposes historical trailing whitespace/blank-EOF warnings, which are recorded instead of bulk-rewriting unrelated source.
- Created the clean local root commit `a81b164` (`chore: establish local agent baseline`) with 198 tracked source/document files and no sensitive/runtime/generated paths.
- Created the isolated worktree `.worktrees/commercial-companion-foundation` on branch `feature/commercial-companion-foundation`; installed runtime Python dependencies and frontend packages with `npm ci`.
- Fresh-worktree verification initially could not import Pytest because runtime-only `requirements.txt` omits development tools. Added pinned `requirements-dev.txt` for Pytest `9.0.3` and Ruff `0.15.13`; no business code was changed.
- `npm ci` reported three existing dependency advisories (two low, one high). Recorded them for explicit pre-launch review instead of mutating the lockfile with an automatic audit fix.
- Isolated-worktree verification passed: Pytest `290 passed` (plus one upstream TestClient deprecation warning), Ruff passed, Harness exited `0`, and the frontend production build passed.
- Root-cause review found the earlier Harness score `0.5` depended on the private root `.env`; the clean worktree correctly used mock defaults and exposed `memory:memory_001`. Added a failing regression test, made default Harness construction explicit with `Settings()`, and recorded the deterministic score `0.16666666666666666` with four known business failures.
- Independent Task 0 spec review found two blockers: incomplete Python dependency locking and state reuse across Harness runs. Added the full `requirements-dev.lock` from the verified environment and a failing identity-isolation regression test.
- Harness now creates one unique run namespace and threads it through memory, RAG, and skill suites. The targeted suite passes, Ruff passes, and two consecutive real Harness invocations produced byte-identical reports without reusing prior identities.
- `pip install --dry-run -r requirements-dev.lock` confirmed every pinned package matches the verified environment. A transient Ruff failure was caused only by passing `requirements-dev.txt` as Python input; the corrected source-only Ruff command passes.
- Task 0 code-quality review found one forward-looking plan issue: Task 1 added database/auth packages without updating the new lock. Revised Task 1 to regenerate `requirements-dev.lock`, verify it from a fresh isolated virtual environment, and include it in the dependency commit.
- Task 0 passed independent specification and code-quality review after the lock/update-plan correction. Final verification before commit: Pytest `292 passed`, Ruff passed, deterministic Harness exited `0`, frontend production build passed, and `git diff --check` passed.

## 2026-05-25 - Real Provider Integration

- Confirmed provider choices after user approval: DashScope OpenAI-compatible LLM, MCP RAG stdio, `qwen3-asr-flash`, `qwen3-tts-flash`, and Qwen TTS voice clone metadata.
- Added implementation plan at `docs/plans/2026-05-25-real-provider-integration.md`.
- Current constraints: keep mock defaults usable offline and sanitize `.env.example` so it does not contain a real API key.
- Completed implementation for real provider clients and factories.
- Verification passed: `python -m pytest tests` reported 231 passed; `python -m ruff check app harness tests` passed; `python -m harness.runners.run_all` exited 0; `npm run build --prefix web` passed.

## 2026-05-25 - Voice Upload Session Selection

- Updated frontend voice behavior per user clarification: uploaded clone is selected for the current page session, but the page no longer reloads saved voices on open.
- Added `tests/unit/test_voice_frontend_contract.py` to lock the session-scoped behavior.
- Verification passed: focused voice tests 18 passed; `npm run build --prefix web` passed; Ruff passed for the new contract test.

## 2026-06-04 - Character Identity Prompt Fix

- Root cause: the default `AgentOrchestrator` graph called the LLM without running `load_context_node` and `build_prompt_node`, so the model did not receive character profile system prompts.
- Fixed graph wiring so every chat turn loads the character profile and builds the system prompt before LLM generation.
- Strengthened the identity instruction so questions like "你是谁" must answer with the character name.
- Verification passed: `python -m pytest tests` reported 234 passed; `python -m ruff check app harness tests` passed; backend smoke returned "我是云翎。".

## 2026-06-04 - Long-Term Memory Storage Fix

- Root cause: memory files were stored under root `memory/` while runtime data conventions expect `data/memory/`; the default chat graph also read memory but did not write new memories after LLM replies.
- Fixed `memory_root` to use `data/memory`, added `data/memory` to standard data directories, and wired `memory_write_node` after `call_llm` in the default orchestrator graph.
- Copied existing root `memory/` contents into `data/memory/` without deleting old files.
- Verification passed: `python -m pytest tests` reported 235 passed; `python -m ruff check app harness tests` passed; backend smoke returned `memory_updates.saved` and updated `data/memory/local_user/character_001/topics/preference.md`.

## 2026-06-04 - Character-Isolated Chat Windows

- Updated frontend state so messages, RAG chunks, and trace are keyed by active `character_id`.
- Updated `ChatPage` so each character has its own page-session conversation id, audio playback, cloned voices, selected voice, and consent state.
- Added `tests/unit/test_character_chat_window_contract.py` to lock the isolation contract.
- Verification passed: `python -m pytest tests` reported 236 passed; `python -m ruff check app harness tests` passed; `npm run build --prefix web` passed.

## 2026-05-25

- Created goal for completing the project from `local_character_voice_agent_implementation.md`.
- Loaded required workflow guidance: using-superpowers, brainstorming, executing-plans, test-driven-development, using-git-worktrees, and planning-with-files.
- Checked project root and discovered this workspace is not a Git repository.
- Created persistent planning files for the implementation session.
- Read implementation-plan headings, project file list, Python project metadata, and requirements.
- Read the plan progress table, MVP acceptance checklist, recommended commands, risks, and final priorities.
- Baseline verification passed: `python -m pytest -q` reported 143 passed, `python -m ruff check app harness tests` passed, and `npm run build --prefix web` passed.
- Read E4 instructions and current agent/RAG/API/LLM code plus existing graph, router, orchestrator, and chat API tests.
- Completed E4. Added `tests/unit/test_rag_graph_integration.py` and `tests/integration/test_chat_with_rag.py`, implemented RAG graph integration in `app/agent/nodes.py`, `app/agent/graph.py`, `app/agent/state.py`, and `app/agent/orchestrator.py`.
- E4 verification passed: targeted E4 tests 5 passed; affected orchestrator tests 19 passed with E4 tests; full `python -m pytest -q` reported 148 passed; Ruff passed.
- Completed E5. Added `web/src/components/RagContextPanel.tsx` and `RagContextPanel.typecheck.tsx`, wired `rag_chunks` state into `ChatPage`, and extended CSS for source display.
- E5 verification passed: `npm run build --prefix web`.
- Completed F1. Added file-backed memory layout helpers and frontmatter parsing/validation.
- F1 verification passed: memory file/frontmatter tests 12 passed; related import/F1 tests 14 passed; Ruff passed.
- Completed F2. Added memory index rebuilding/loading and per-conversation session state tracking.
- F2 verification passed: memory index/session tests 6 passed; Ruff passed.
- Completed F3. Added rule-based memory retrieval with cooldown/strong-match bypass and memory context assembly.
- F3 verification passed: F3 tests 5 passed; F1-F3 memory suite 23 passed; Ruff passed.
- Completed F4. Added deterministic memory extraction, strict filtering, topic matching, auto-creation, and turn-level writing.
- F4 verification passed: F4 tests 6 passed; F1-F4 memory suite 29 passed; Ruff passed.
- Completed F5. Added memory search/write skills, default registry registration, memory list/delete API routes, and memory manager list/delete operations.
- F5 verification passed: target tests 4 passed; related skill/API/memory suite 54 passed; Ruff passed.
- Completed F6. Added frontend memory API client, `MemoryPanel`, `MemoryTopic` type, and ChatPage integration.
- Phase F verification passed: full Python suite 180 passed, Ruff passed, frontend build passed.
- Completed G1. Added context loading for character profile and memory topics/context into `AgentState`.
- G1 verification passed: G1 tests 2 passed; related agent/memory tests 26 passed; Ruff passed.
- Completed G2. Added per-turn skill planning predicates and `route_node`.
- G2 verification passed: G2/router tests 18 passed; Ruff passed.
- Completed G3. Added tool-output summarization, prompt-building node, safety policy, and safety node.
- G3 verification passed: G3 tests 4 passed; related prompt/safety/orchestrator tests 35 passed; Ruff passed.
- Completed G4. Added JSON conversation persistence and response assembly helpers.
- G4 verification passed: chat persistence and affected chat tests 23 passed; Ruff passed.
- Completed G5. Added synchronous event bus and public skill error trace helper; verified RAG failures are isolated.
- Phase G verification passed: full Python suite 195 passed, Ruff passed, frontend build passed.
- Completed H1. Added five harness datasets and dataset loading/validation helpers.
- H1 verification passed: dataset contract tests 3 passed; Ruff passed.
- Completed H2. Added memory, RAG, persona/safety, and latency metrics.
- H2 verification passed: metrics tests 4 passed; Ruff passed.
- Completed H3. Added harness runners and report writer.
- H3 verification passed: runner tests 2 passed; Ruff passed; `python -m harness.runners.run_all` generated `harness/reports/latest_report.json`.
- Completed H4. Added harness run API and frontend harness panel/page.
- Phase H verification passed: full Python suite 205 passed, Ruff passed, frontend build passed.
- Completed I1. Reworked ChatPage into role/chat/debug columns and centralized debug panel refresh in the page.
- I1 verification passed: frontend build passed.
- Completed I2. Added chat and selected-character external stores, and moved ChatPage state usage onto those stores.
- I2 verification passed: frontend build passed.
- Completed I3. Added README and ran MVP acceptance commands.
- I3 verification passed: `python -m pytest tests` 205 passed, `python -m ruff check app harness` passed, `python -m harness.runners.run_all` passed, and frontend build passed.
- Completed J1. Added mock ASR/TTS clients with disabled-voice factory paths and local wav placeholder generation under `data/audio_outputs`.
- J1 verification passed: `python -m pytest -q tests\unit\test_voice_clients.py` 2 passed.
- Completed J2. Added voice skills, `VoiceChatResponse`, `/api/voice-chat`, `/api/voice-audio/{file_name}`, and app-level ASR/TTS dependency injection.
- J2 verification passed: voice client/skill/API tests 7 passed; affected registry/API/config tests 33 passed.
- Completed J3. Added frontend `VoiceRecorder`, `AudioPlayer`, `voiceApi`, voice types, `VITE_VOICE_ENABLED` typing, and ChatPage voice integration gated behind `VITE_VOICE_ENABLED=true`.
- J3 verification passed: `npm run build --prefix web` passed; `python -m ruff check app harness tests\unit\test_voice_clients.py tests\unit\test_voice_skills.py tests\integration\test_voice_chat_api.py` passed.
- Completed K1. Added authorized voice sample upload at `/api/voices`, consent JSON validation, and rejection for public figure/official character/celebrity/voice actor descriptions.
- Completed K2. Added `VoiceCloneClient`, `VoiceCloneSkill`, local voice metadata/sample storage under `data/voices`, voice listing, and deletion.
- Completed K3. Added frontend `VoiceConsent`, `VoiceSelector`, voice list/upload/delete API calls, default voice selection behavior, and AI synthesis labeling in the selector/player.
- K verification passed: voice backend suite 14 passed, Ruff passed, and `npm run build --prefix web` passed.
- Final verification passed after documentation/plan updates: `python -m pytest tests` collected 219 items and passed all, `python -m ruff check app harness tests` passed, `python -m harness.runners.run_all` exited 0 and regenerated `harness/reports/latest_report.json`, and `npm run build --prefix web` passed.
- Final local smoke passed: FastAPI backend started on port 8000 and `http://127.0.0.1:8000/health` returned 200; Vite frontend started on port 5173 and `http://127.0.0.1:5173/` returned 200.
- Added `final_report.md` with completed scope, verification evidence, local smoke URLs, and residual notes.
- 按用户要求将对外交付文档改为中文：已更新 `README.md` 和 `final_report.md`。
