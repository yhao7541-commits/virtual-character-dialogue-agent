# Findings

## 2026-07-17 - Companion Commercialization Planning

- The approved direction is a narrow AI companion for adults who want low-pressure emotional support and a place to confide, rather than a broad Character.AI-style platform.
- The product promise is: listen before advising, remember important follow-ups with user confirmation, and avoid manipulative dependency mechanics.
- Current reusable strengths include LangGraph orchestration, character profiles, file-backed memory, MCP RAG, trace logging, a harness, real/mock LLM and voice providers, and a React frontend.
- Current commercialization gaps include no repository-level Git history, fixed/local user assumptions, file-backed runtime persistence, no authentication/subscription boundary, a developer-oriented UI, and an undersized harness with two skill-routing failures in the latest report.
- MVP scope should keep one companion, three support modes, confirmed event/emotion/follow-up memory, text-first chat, adult gating, AI disclosure, safety classification, usage/cost measurement, feedback capture, and replaceable payment entitlements.
- Defer voice cloning, UGC characters, marketplace/recommendation systems, broad proactive messaging, mobile apps, and scale architecture until retention and willingness-to-pay are validated.
- Public release in China requires a separate compliance review for generative-AI service registration/filing, AIGC labeling, privacy, website/app qualifications, and payment operations; implementation can provide the technical hooks but cannot complete external approvals.
- `app/core/config.py` already exposes `database_url` with a local SQLite default, but no ORM or migration dependency is installed.
- `app/api/chat.py`, `app/api/memory.py`, and `app/api/voice.py` trust caller-supplied `user_id`; the frontend hard-codes `USER_ID = "local_user"`, so authentication must derive user identity server-side before any public use.
- `AgentOrchestrator` is injectable and already separates graph invocation, persistence, post-reply memory extraction, and summary updates. The commercial flow can preserve this boundary while replacing persistence and memory services behind explicit interfaces.
- The current default orchestrator graph is `initialize -> load_context -> build_prompt -> call_llm -> finalize`; support-mode classification and risk gates can be inserted as focused nodes without replacing LangGraph.
- Existing safety behavior is deterministic post-processing and is not sufficient for emotional-risk classification; input risk and output boundary checks need separate testable services.
- The current React `ChatPage` mixes character selection, debug panels, memory, voice cloning, and chat orchestration in one large page and hard-codes the local user. The consumer MVP should add an auth/session boundary, remove developer panels from the default route, and keep voice cloning disabled.
- No `.gitignore` exists. Before Git initialization, exclusions must cover `.env`, virtual environments, caches, logs, frontend build/dependency output, local databases, conversations, memories, uploaded voice samples, and generated audio.
- The live serial baseline is `6 failed, 284 passed`. The character API has a real compatibility regression because the new optional `welcome_description` is serialized as `null` for older profiles.
- Three failing integration assertions still encode the superseded synchronous RAG-route/synchronous-memory design. Current focused unit contracts instead require LLM tool-based RAG and post-reply memory extraction, so those integration fixtures need to exercise the current boundary rather than restoring the old architecture.
- The voice frontend contract still asserts the old button copy `上传并克隆声音`; the current UI says `上传音色样本` while preserving session-scoped selection behavior.
- A plain `memory/` ignore rule also matches the source package `app/memory/`. Runtime paths must be root-anchored as `/memory/` and `/data/` before staging the initial repository.
- The original root Harness result was environment-dependent because `AgentOrchestrator()` read the private root `.env`. The deterministic clean-worktree baseline explicitly uses `Settings()`, exits `0` with score `0.16666666666666666`, and records four expected mock-path business failures: `memory:memory_001`, `rag:rag_001`, `skill_routing:skill_001`, and `skill_routing:skill_002`.
- Initial staging also exposed generated TypeScript build metadata and emitted Vite config files. `*.tsbuildinfo`, `/web/vite.config.js`, and `/web/vite.config.d.ts` are build artifacts and must stay out of the baseline commit.
- A fresh worktree cannot reproduce the test commands from `requirements.txt` alone because Pytest and Ruff were only present in the original local virtual environment. `requirements-dev.txt` records direct development intent, while `requirements-dev.lock` freezes the full verified Python dependency closure.
- `npm ci` reproduces the current lockfile but reports three existing dependency vulnerabilities (two low, one high). Do not run an unreviewed `npm audit fix`; assess and upgrade deliberately before public launch.
- Default Harness runs now generate disjoint user and conversation identities per invocation. Two consecutive real runs produced byte-identical reports while avoiding all prior static IDs; generated files remain under ignored `data/`.

## 2026-05-25

- Project root contains `app/`, `harness/`, `tests/`, `web/`, `pyproject.toml`, `requirements.txt`, `DEV_SPEC.md`, and `local_character_voice_agent_implementation.md`.
- No existing `task_plan.md`, `progress.md`, or `findings.md` were present before this session.
- `local_character_voice_agent_implementation.md` exists and is large, so it must be reviewed by section rather than assumed complete.
- The implementation plan contains detailed phases A-K and Phase 0-10 mappings, including text chat, characters, skills, RAG, memory, LangGraph orchestration, harness, frontend panels, voice, and authorized voice cloning.
- Existing project files already include backend modules for `app/api`, `app/agent`, `app/characters`, `app/llm`, `app/rag`, `app/skills`, plus React frontend files and many unit/integration tests.
- `requirements.txt` currently lists FastAPI, Uvicorn, Pydantic, LangChain, LangGraph, python-multipart, PyYAML, HTTPX, and NumPy.
- The plan progress table marks A1-D5 and E1-E3 complete. The first unfinished task is E4: integrate the RAG router and orchestrator.
- MVP scope is phases A-I. The plan explicitly lists voice cloning, real-time interruption, 3D avatar, multi-character group chat, complex relationship/emotion systems, and login as out of MVP.
- Final priority order is A through K, with Agent Core/RAG/Memory/Skill/Harness before voice work.
- E4 requires `route_rag`, conditional routing to `rag_search` or `call_llm`, safe skipped/error traces for `rag.search`, and unchanged chat response schema.
- Current graph is a minimal `initialize -> call_llm -> finalize` flow; existing tests also support custom nodes and conditional edges.
- Current `classify_route()` already handles explicit RAG/chat keywords, optional LLM routing, low-confidence fallback, and query rewriting.
- `format_rag_block()` already formats retrieved chunks for prompt context, so E4 can reuse it instead of inventing a second RAG prompt format.
- During E4, always invoking the route LLM for plain chat broke the existing single-call contract. The fix keeps plain one-turn chat on the cheap fallback path and reserves route traces for RAG paths.
- E5 follows the existing frontend pattern of compile-time `.typecheck.tsx` files because the web app does not currently have a JS test runner.
- F1 uses project-root `memory/{user_id}/{character_id}` as specified, with tests isolated by changing cwd to a temporary directory.
- F2 keeps `session_state.json` as the current conversation state file and uses `load_session_state()` to bind `mark_topics_loaded()` to a conversation context.
- F3 retrieval marks selected topics as loaded, so repeated retrievals in the same conversation respect cooldown unless the score crosses the strong-match threshold.
- F4 deliberately avoids speculative LLM extraction for now; the first implementation only saves explicit or stable long-term signals and rejects sensitive data by default.
- F5 expands the default skill registry from two built-ins to four: character, safety, memory.search, and memory.write.
- F6 uses `GET /api/memory` and `DELETE /api/memory/topics/{topic_path}` directly from the side panel; topic deletion updates local UI state after the API succeeds.
- G1 keeps `load_context_node()` independent for now; default graph wiring remains unchanged until the G route/tool/prompt nodes are implemented.
- G2 plans `tts.synthesize` only for explicit voice/read-aloud requests, but no TTS skill is registered until phase J.
- G3 keeps safety post-processing local and deterministic; it redacts unsafe identity/voice claims without exposing hidden prompts or chain-of-thought.
- G4 stores conversations under `data/conversations/{conversation_id}.json` using the existing project `data_dir()` helper.
- G5 event publishing intentionally swallows handler errors so observability hooks cannot break the chat path.
- H1 data cases use a consistent `expected` object even for skill routing, so the dataset contract can stay simple.
- H2 RAG suppression treats absent or non-ok `rag.search` traces as correctly suppressed.
- H3 default CLI currently scores the mock agent low, which is expected for the baseline mock path; the runner still exits successfully and records failed cases.
- H4 adds a simple in-app Chat/Harness view switch instead of introducing a router dependency.
- I1 keeps the chat input inside the center column, so the debug column cannot overlap or cover the input.
- I2 leaves `ChatInput` draft local to the component, so resetting conversation debug state does not clear unsent text.
- I3 confirms MVP phases A-I are stable before voice work begins.
- J1/J2 keep voice backends mock-first. `VOICE_ENABLED=false` still uses local mock clients and does not initialize any real ASR/TTS backend.
- J2 returns `/api/voice-audio/{file_name}` instead of local absolute paths, so the frontend does not receive private filesystem paths for generated TTS output.
- J3 gates the voice recorder/player behind `VITE_VOICE_ENABLED=true`; default frontend builds keep the voice entry hidden while preserving component/API contracts.
- K1/K2 treat local voices as metadata plus copied samples under `data/voices/{user_id}/{voice_id}`. API responses expose relative `storage_path`, not absolute local paths.
- K consent validation is intentionally conservative: it rejects public figure, official character, celebrity, and voice actor wording even if the user marks `authorized=true`.
- K3 keeps cloned voices opt-in. Uploading a voice does not auto-select it; the user must choose it from `VoiceSelector`.
