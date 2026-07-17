# Character Isolated Chat Windows Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep each character's chat window state isolated during the current frontend page session.

**Architecture:** The backend already isolates conversations and memory by `character_id`; the missing piece is frontend state. `chatStore` and `traceStore` will keep per-character snapshots keyed by `character_id`, while `ChatPage` stores per-character conversation/audio/voice UI state.

**Tech Stack:** React, TypeScript, Vite, existing store modules.

---

### Task 1: Per-Character Frontend State

**Files:**
- Modify: `web/src/stores/chatStore.ts`
- Modify: `web/src/stores/traceStore.ts`
- Modify: `web/src/stores/characterStore.ts`
- Modify: `web/src/pages/ChatPage.tsx`
- Test: `tests/unit/test_character_chat_window_contract.py`

- [x] **Step 1: Write failing contract test**
- [x] **Step 2: Implement keyed chat/rag/trace store state**
- [x] **Step 3: Persist per-character conversation/audio/voice state in `ChatPage`**
- [x] **Step 4: Run frontend build and focused contract tests**
