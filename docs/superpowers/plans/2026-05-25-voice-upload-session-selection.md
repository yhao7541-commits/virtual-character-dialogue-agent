# Voice Upload Session Selection Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the frontend clone a voice from an uploaded audio file, select it for subsequent TTS in the current page session, and require re-upload after reopening the page.

**Architecture:** The backend voice clone and TTS metadata path already exists. This change is frontend-only: `ChatPage` stops loading persisted voices on mount, appends newly cloned voices to local React state, and selects the new voice immediately.

**Tech Stack:** React, TypeScript, Vite, existing FastAPI voice endpoints.

---

### Task 1: Frontend Voice Upload Behavior

**Files:**
- Modify: `web/src/pages/ChatPage.tsx`
- Test: `tests/unit/test_voice_frontend_contract.py`

- [x] **Step 1: Write the failing contract test**

Check that `ChatPage` no longer imports or calls `loadVoices`, that uploading a voice calls `setSelectedVoiceId(voice.id)`, and that the upload button text is explicit.

- [x] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/unit/test_voice_frontend_contract.py -q`
Expected: FAIL because current code still loads persisted voices and does not auto-select the uploaded clone.

- [x] **Step 3: Write minimal implementation**

Remove `loadVoices` from `ChatPage`, remove the mount effect that loads persisted voice records, call `setSelectedVoiceId(voice.id)` after successful upload, and rename the upload button text to `上传并克隆声音`.

- [x] **Step 4: Run focused verification**

Run: `python -m pytest tests/unit/test_voice_frontend_contract.py -q`
Expected: PASS.

- [x] **Step 5: Run frontend build**

Run: `npm run build --prefix web`
Expected: TypeScript and Vite build pass.
