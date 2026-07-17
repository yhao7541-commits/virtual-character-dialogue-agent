# Task Plan

Goal: Complete the original project described by `local_character_voice_agent_implementation.md`, then turn it into a small-scale, chargeable AI companion MVP for adults.

## Status

| Phase | Status | Verification |
| --- | --- | --- |
| 1. Review implementation plan and repository context | complete | Resume from E4; A-D and E1-E3 are already marked complete in source plan |
| 2. Establish baseline tests and runtime checks | complete | `python -m pytest -q`, `python -m ruff check app harness tests`, `npm run build --prefix web` all pass |
| 3. Implement plan tasks test-first where code behavior changes | complete | A-I were already completed earlier; J/K voice and local authorized voice tasks were added with failing tests first and then implemented |
| 4. Integrate application flows and documentation | complete | README, frontend voice integration, backend voice routes, and project progress table updated |
| 5. Final verification and handoff | complete | `python -m pytest tests`, `python -m ruff check app harness tests`, `python -m harness.runners.run_all`, and `npm run build --prefix web` passed |
| 6. Connect real LLM/RAG/ASR/TTS providers | complete | `python -m pytest tests`, `python -m ruff check app harness tests`, `python -m harness.runners.run_all`, and `npm run build --prefix web` passed |
| 7. Define commercial companion MVP design and implementation plan | complete | Chinese design and first product-foundation implementation plan passed independent review |
| 8. Establish safe version control and current baseline | in_progress | Git initialized with safe exclusions; six serial baseline failures are being classified and repaired before the initial commit |
| 9. Implement multi-user product foundation | pending | Authentication, persistent user isolation, migrations, and isolation tests pass |
| 10. Implement companion experience | pending | Support-mode classification, confirmed event memory, follow-up flow, and regression tests pass |
| 11. Implement safety and product-facing UX | pending | Adult gate, AI disclosure, risk handling, consumer UI, and safety tests pass |
| 12. Implement monetization and analytics boundaries | pending | Entitlements, usage/cost events, feedback funnel, and payment-provider interface tests pass |
| 13. Production-readiness verification and handoff | pending | Full backend/frontend suites, migration checks, smoke test, and deployment checklist pass |

## Decisions

- No Git repository was originally detected at project root. The approved implementation bootstrap now initializes Git only after runtime data, secrets, caches, databases, audio, dependencies, builds, and local worktrees are excluded.
- Planning files are stored in the project root for durable progress tracking.
- E4 preserves the old single-LLM-call behavior for plain one-turn chat. RAG route tracing is emitted for RAG paths, while plain chat keeps the existing `llm.generate` trace shape.
- Real providers will remain opt-in through environment variables; mock defaults must keep local tests and startup offline.
- The first commercial release targets adults and a single companion with three support modes: listening, comforting, and problem-solving.
- The public MVP is text-first. Voice cloning, a character marketplace, UGC characters, and public RAG/debug panels are deferred.
- External payment credentials, public hosting accounts, and regulatory filings remain user-provided dependencies; local code must keep provider boundaries replaceable.

## Errors Encountered

| Error | Attempt | Resolution |
| --- | --- | --- |
| `fatal: not a git repository` | Checked branch/status before worktree setup | Continue in current workspace and avoid git-only workflow steps |
| `rg.exe: Access is denied` | Tried repository file discovery with `rg --files` | Use PowerShell `Get-ChildItem` and `Select-String` for this workspace |
| Parallel baseline commands shared file-backed runtime state and left duplicate Pytest/Harness processes | Initially launched backend tests and Harness together | Terminated only the exact Harness processes started by this run; all further stateful verification is serialized |
| Serial baseline: 6 failed, 284 passed | Ran `python -m pytest tests -q` after removing concurrency | One real optional-field response regression plus stale integration/frontend contracts identified; repair and rerun targeted tests before the full suite |
| Initial staged path scan matched `app/memory/`; secret scan matched example/test values | Used patterns written for a mature repository against a first commit | Root-anchor runtime `memory/`, classify key-shaped values without printing them, and reject only non-placeholder matches |
| Full initial `git diff --cached --check` reports historical trailing whitespace/blank EOFs | Every pre-existing file is an addition because the repository has no history | Preserve unrelated files; require the scoped implementation diff check to pass and record the historical baseline |
