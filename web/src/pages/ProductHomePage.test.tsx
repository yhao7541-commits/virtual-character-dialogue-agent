import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { OutboxTurn } from "../stores/productChatOutbox";
import type { CompanionChatResponse, Memory, ProductMessage } from "../types";
import ProductHomePage from "./ProductHomePage";

const mocks = vi.hoisted(() => ({
  approveMemoryProposal: vi.fn(),
  createConversation: vi.fn(),
  dismissFollowUp: vi.fn(),
  editMemoryProposal: vi.fn(),
  getCurrentConversation: vi.fn(),
  listDueFollowUps: vi.fn(),
  listMemoryProposals: vi.fn(),
  listMessages: vi.fn(),
  logout: vi.fn(),
  rejectMemoryProposal: vi.fn(),
  showFollowUp: vi.fn(),
  updateCompanionProfile: vi.fn(),
  clearAuth: vi.fn(),
  setAuthUser: vi.fn(),
  enqueue: vi.fn(),
  retryFailed: vi.fn(),
  abandon: vi.fn(),
  acknowledgeRecovery: vi.fn(),
  reconcileNow: vi.fn(),
  useCompanionOutbox: vi.fn(),
  callbacks: {} as {
    companionName?: string;
    onResult?: (result: CompanionChatResponse) => void;
  },
  snapshot: {
    turns: [] as OutboxTurn[],
    recoveryDrafts: [] as Array<{
      message: string;
      createdAt: string;
      reason: "request_id_conflict" | "conversation_not_found";
    }>,
    status: "idle",
    error: null as null | { code: string; action: string }
  }
}));

vi.mock("../api/authApi", () => ({ logout: mocks.logout }));
vi.mock("../api/companionApi", () => ({
  COMPANION_NAME: "云翎",
  approveMemoryProposal: mocks.approveMemoryProposal,
  createConversation: mocks.createConversation,
  dismissFollowUp: mocks.dismissFollowUp,
  editMemoryProposal: mocks.editMemoryProposal,
  getCurrentConversation: mocks.getCurrentConversation,
  listDueFollowUps: mocks.listDueFollowUps,
  listMemoryProposals: mocks.listMemoryProposals,
  listMessages: mocks.listMessages,
  rejectMemoryProposal: mocks.rejectMemoryProposal,
  showFollowUp: mocks.showFollowUp,
  updateCompanionProfile: mocks.updateCompanionProfile
}));
vi.mock("../stores/authStore", () => ({
  clearAuth: mocks.clearAuth,
  setAuthUser: mocks.setAuthUser
}));
vi.mock("../hooks/useCompanionOutbox", () => ({
  useCompanionOutbox: mocks.useCompanionOutbox
}));

const user = {
  id: "user-1",
  email: "user@example.com",
  companion_name: "晚星",
  support_preference: "comfort" as const,
  onboarding_complete: true
};

const conversation = {
  id: "conversation-1",
  companion_id: "character_001",
  status: "active" as const,
  last_message_at: null,
  created_at: "2026-07-22T00:00:00.000Z",
  updated_at: "2026-07-22T00:00:00.000Z"
};

function turn(overrides: Partial<OutboxTurn> = {}): OutboxTurn {
  return {
    accountId: user.id,
    conversationId: conversation.id,
    requestId: crypto.randomUUID(),
    message: "今天有点累",
    createdAt: "2026-07-22T00:00:00.000Z",
    status: "queued",
    ...overrides
  };
}

function message(id: string, role: ProductMessage["role"], content: string): ProductMessage {
  return {
    id,
    conversation_id: conversation.id,
    role,
    content,
    support_mode: null,
    risk_level: null,
    response_source: role === "assistant" ? "model" : null,
    created_at: "2026-07-22T00:00:00.000Z"
  };
}

async function renderPage() {
  const view = render(<ProductHomePage user={user} />);
  await screen.findByRole("heading", { name: "晚星" });
  return view;
}

describe("ProductHomePage companion experience", () => {
  beforeEach(() => {
    Object.defineProperty(HTMLElement.prototype, "scrollTo", {
      configurable: true,
      value: vi.fn()
    });
    sessionStorage.clear();
    Object.values(mocks).forEach((value) => {
      if (typeof value === "function" && "mockReset" in value) value.mockReset();
    });
    mocks.snapshot.turns = [];
    mocks.snapshot.recoveryDrafts = [];
    mocks.snapshot.status = "idle";
    mocks.snapshot.error = null;
    mocks.callbacks = {};
    mocks.getCurrentConversation.mockResolvedValue(conversation);
    mocks.listMessages.mockResolvedValue({ items: [], next_cursor: null });
    mocks.listMemoryProposals.mockResolvedValue({ items: [], next_cursor: null });
    mocks.listDueFollowUps.mockResolvedValue({ items: [], next_cursor: null });
    mocks.reconcileNow.mockResolvedValue(undefined);
    mocks.useCompanionOutbox.mockImplementation((options) => {
      mocks.callbacks = options;
      return {
        ...mocks.snapshot,
        enqueue: mocks.enqueue,
        retryFailed: mocks.retryFailed,
        abandon: mocks.abandon,
        acknowledgeRecovery: mocks.acknowledgeRecovery,
        reconcileNow: mocks.reconcileNow
      };
    });
    mocks.enqueue.mockImplementation((input) => {
      const queued = turn({
        requestId: `00000000-0000-4000-8000-00000000000${mocks.snapshot.turns.length}`,
        message: input.message,
        supportMode: input.supportMode,
        followUpMemoryId: input.followUpMemoryId
      });
      mocks.snapshot.turns.push(queued);
      mocks.snapshot.status = "queued";
      return queued;
    });
  });

  afterEach(cleanup);

  it("renders the shared shell, navigation and dynamic AI identity without developer UI", async () => {
    await renderPage();

    expect(screen.getByLabelText("产品导航")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "主导航" })).toBeInTheDocument();
    expect(screen.getAllByRole("radio", { name: /跟随系统|浅色|深色/ })).toHaveLength(3);
    expect(screen.getByText("AI 陪伴，不是真人 · 不是心理咨询或紧急服务")).toBeInTheDocument();
    expect(screen.queryByText("开发对话")).not.toBeInTheDocument();
    expect(screen.queryByText("RAG")).not.toBeInTheDocument();
  });

  it("persists three optimistic turns immediately while keeping the composer editable", async () => {
    const browser = userEvent.setup();
    await renderPage();
    const composer = screen.getByRole("textbox", { name: "给晚星发消息" });

    for (const text of ["第一条", "第二条", "第三条"]) {
      await browser.type(composer, text);
      await browser.click(screen.getByRole("button", { name: "发送" }));
      expect(composer).toHaveValue("");
      expect(composer).toBeEnabled();
    }

    expect(mocks.enqueue).toHaveBeenCalledTimes(3);
    expect(screen.getByText("第一条")).toBeInTheDocument();
    expect(screen.getByText("第二条")).toBeInTheDocument();
    expect(screen.getByText("第三条")).toBeInTheDocument();
    expect(screen.getAllByText("排队中")).toHaveLength(3);
  });

  it("retains the draft when durable enqueue fails", async () => {
    mocks.enqueue.mockImplementationOnce(() => {
      throw new Error("Companion outbox cannot exceed 20 turns");
    });
    const browser = userEvent.setup();
    await renderPage();
    const composer = screen.getByRole("textbox", { name: "给晚星发消息" });

    await browser.type(composer, "请保留这段话");
    await browser.click(screen.getByRole("button", { name: "发送" }));

    expect(composer).toHaveValue("请保留这段话");
    expect(screen.getByText("发送队列已满，请处理已有消息后再试。")).toBeInTheDocument();
  });

  it("retains the draft when durable storage fails", async () => {
    mocks.enqueue.mockImplementationOnce(() => {
      throw new Error("sessionStorage quota exceeded");
    });
    const browser = userEvent.setup();
    await renderPage();
    const composer = screen.getByRole("textbox", { name: "给晚星发消息" });

    await browser.type(composer, "存储失败也不能丢");
    await browser.click(screen.getByRole("button", { name: "发送" }));

    expect(composer).toHaveValue("存储失败也不能丢");
    expect(screen.getByText("消息未能安全保存，正文仍在输入框中，请重试。")).toBeInTheDocument();
  });

  it("captures and clears the next support choice without disabling choices", async () => {
    const browser = userEvent.setup();
    await renderPage();
    const comfort = screen.getByRole("button", { name: "安慰我一下" });

    await browser.click(comfort);
    await browser.type(screen.getByRole("textbox", { name: "给晚星发消息" }), "陪陪我");
    await browser.click(screen.getByRole("button", { name: "发送" }));

    expect(mocks.enqueue).toHaveBeenCalledWith(expect.objectContaining({
      message: "陪陪我",
      supportMode: "comfort"
    }));
    expect(comfort).toBeEnabled();
    expect(comfort).toHaveAttribute("aria-pressed", "false");
  });

  it("renders queued, sending, unknown and failed turn actions", async () => {
    const queued = turn({ message: "排队消息", status: "queued" });
    const sending = turn({
      message: "发送消息",
      status: "sending",
      companionNameAtDispatch: "旧名字"
    });
    const unknown = turn({ message: "待确认消息", status: "unknown" });
    const failed = turn({ message: "失败消息", status: "failed" });
    mocks.snapshot.turns = [queued, sending, unknown, failed];
    mocks.snapshot.status = "queued";
    mocks.snapshot.error = { code: "validation_failed", action: "edit_and_retry" };
    const browser = userEvent.setup();
    await renderPage();

    expect(screen.getByText("排队中")).toBeInTheDocument();
    expect(screen.getByText("旧名字在认真听")).toBeInTheDocument();
    expect(screen.getByText("正在确认上一条消息是否已送达")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /放弃.*待确认/ })).not.toBeInTheDocument();
    expect(screen.getByText("消息内容未通过校验")).toBeInTheDocument();

    await browser.click(screen.getByRole("button", { name: "手动重新确认" }));
    await browser.click(screen.getByRole("button", { name: "使用新请求重试" }));
    await browser.click(screen.getByRole("button", { name: "放弃这条消息" }));
    expect(mocks.reconcileNow).toHaveBeenCalled();
    expect(mocks.retryFailed).toHaveBeenCalledWith(failed.requestId);
    expect(mocks.abandon).toHaveBeenCalledWith(failed.requestId);
  });

  it("keeps recovery drafts available for explicit confirmation and re-enqueue", async () => {
    mocks.snapshot.recoveryDrafts = [{
      message: "必须保留的正文",
      createdAt: "2026-07-22T00:00:00.000Z",
      reason: "request_id_conflict"
    }];
    mocks.acknowledgeRecovery.mockReturnValue(mocks.snapshot.recoveryDrafts[0]);
    const browser = userEvent.setup();
    await renderPage();

    expect(screen.getByText("必须保留的正文")).toBeInTheDocument();
    await browser.click(screen.getByRole("button", { name: "确认并重新排队" }));
    expect(mocks.acknowledgeRecovery).toHaveBeenCalledWith(0);
    expect(mocks.enqueue).toHaveBeenCalledWith(expect.objectContaining({ message: "必须保留的正文" }));
  });

  it("keeps every recovery draft durable until all have been confirmed", async () => {
    mocks.snapshot.recoveryDrafts = [
      { message: "第一段恢复正文", createdAt: "2026-07-22T00:00:00.000Z", reason: "request_id_conflict" },
      { message: "第二段恢复正文", createdAt: "2026-07-22T00:00:01.000Z", reason: "request_id_conflict" }
    ];
    mocks.acknowledgeRecovery
      .mockReturnValueOnce(mocks.snapshot.recoveryDrafts[1])
      .mockReturnValueOnce(mocks.snapshot.recoveryDrafts[0]);
    const browser = userEvent.setup();
    await renderPage();

    await browser.click(screen.getAllByRole("button", { name: "确认保留这段正文" })[0]);
    expect(mocks.acknowledgeRecovery).not.toHaveBeenCalled();
    expect(screen.getByText("第一段恢复正文")).toBeInTheDocument();
    expect(screen.getByText("第二段恢复正文")).toBeInTheDocument();

    await browser.click(screen.getByRole("button", { name: "确认保留这段正文" }));
    expect(mocks.acknowledgeRecovery).toHaveBeenNthCalledWith(1, 1);
    expect(mocks.acknowledgeRecovery).toHaveBeenNthCalledWith(2, 0);
    expect(mocks.enqueue).toHaveBeenNthCalledWith(1, expect.objectContaining({ message: "第一段恢复正文" }));
    expect(mocks.enqueue).toHaveBeenNthCalledWith(2, expect.objectContaining({ message: "第二段恢复正文" }));
  });

  it("replaces an optimistic turn with official messages without duplicates", async () => {
    const optimistic = turn({ message: "同一条正文", status: "sending" });
    mocks.snapshot.turns = [optimistic];
    const view = await renderPage();
    const result: CompanionChatResponse = {
      request_id: optimistic.requestId,
      conversation_id: conversation.id,
      support_mode: "comfort",
      support_mode_source: "request_override",
      user_message: message("official-user", "user", "同一条正文"),
      assistant_message: message("official-assistant", "assistant", "我听见了"),
      memory_proposals: []
    };

    mocks.callbacks.onResult?.(result);
    view.rerender(<ProductHomePage user={user} />);

    await waitFor(() => expect(screen.getAllByText("同一条正文")).toHaveLength(1));
    expect(screen.getByText("我听见了")).toBeInTheDocument();
  });

  it("updates the title inline, retains failed input, and keeps the sending name snapshot", async () => {
    mocks.snapshot.turns = [turn({
      message: "改名前发送",
      status: "sending",
      companionNameAtDispatch: "晚星"
    })];
    mocks.updateCompanionProfile
      .mockRejectedValueOnce(new Error("暂时保存不了"))
      .mockResolvedValueOnce({ ...user, companion_name: "月桥" });
    const browser = userEvent.setup();
    await renderPage();

    await browser.click(screen.getByRole("button", { name: "修改角色名字" }));
    const nameInput = screen.getByRole("textbox", { name: "角色名字" });
    await browser.clear(nameInput);
    await browser.type(nameInput, "月桥");
    await browser.click(screen.getByRole("button", { name: "保存名字" }));
    expect(nameInput).toHaveValue("月桥");
    expect(screen.getByText("暂时保存不了")).toBeInTheDocument();

    await browser.click(screen.getByRole("button", { name: "保存名字" }));
    expect(await screen.findByRole("heading", { name: "月桥" })).toBeInTheDocument();
    expect(screen.getByText("晚星在认真听")).toBeInTheDocument();
    expect(mocks.callbacks.companionName).toBe("月桥");
    expect(mocks.setAuthUser).toHaveBeenCalledWith(expect.objectContaining({ companion_name: "月桥" }));
  });

  it("preserves memory approval and follow-up continuation APIs", async () => {
    const dueMemory: Memory = {
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      companion_id: "character_001",
      kind: "event",
      content: "记得你今天要做汇报",
      follow_up_at: "2026-07-22T00:00:00.000Z",
      follow_up_status: "shown",
      follow_up_shown_at: "2026-07-22T00:00:00.000Z",
      follow_up_resolved_at: null,
      created_at: "2026-07-21T00:00:00.000Z",
      updated_at: "2026-07-22T00:00:00.000Z"
    };
    mocks.listMemoryProposals.mockResolvedValue({
      items: [{
        id: "proposal-1",
        companion_id: "character_001",
        kind: "event",
        content: "用户明天汇报",
        reason_code: "future_event",
        follow_up_at: null,
        status: "pending",
        created_at: "2026-07-22T00:00:00.000Z",
        resolved_at: null
      }],
      next_cursor: null
    });
    mocks.listDueFollowUps.mockResolvedValue({ items: [dueMemory], next_cursor: null });
    mocks.showFollowUp.mockResolvedValue(dueMemory);
    mocks.approveMemoryProposal.mockResolvedValue(dueMemory);
    const browser = userEvent.setup();
    await renderPage();

    await browser.click(screen.getByRole("button", { name: "记住" }));
    expect(mocks.approveMemoryProposal).toHaveBeenCalledWith("proposal-1");
    await browser.click(screen.getByRole("button", { name: "继续聊" }));
    expect(screen.getByText("正在继续上次回访的话题")).toBeInTheDocument();
  });
});
