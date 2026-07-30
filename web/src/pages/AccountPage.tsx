import { FormEvent, useState } from "react";

import {
  changePassword,
  deleteAccount,
  downloadAccountExport,
} from "../api/accountApi";
import type { User } from "../types";

type AccountPageProps = {
  onAccountDeleted: () => void;
  user: User;
};

export default function AccountPage({
  onAccountDeleted,
  user,
}: AccountPageProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [deletePassword, setDeletePassword] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handlePasswordChange(event: FormEvent) {
    event.preventDefault();
    setBusyAction("password");
    setError(null);
    setFeedback(null);
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setFeedback("密码已更新，其他设备上的登录已退出。");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "密码修改失败");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExport() {
    setBusyAction("export");
    setError(null);
    setFeedback(null);
    try {
      await downloadAccountExport();
      setFeedback("数据文件已开始下载。");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "数据导出失败");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDelete(event: FormEvent) {
    event.preventDefault();
    if (
      !window.confirm(
        "确定永久删除账户吗？全部私有角色、对话与记忆都会删除，且无法恢复。",
      )
    ) {
      return;
    }
    setBusyAction("delete");
    setError(null);
    setFeedback(null);
    try {
      await deleteAccount(deletePassword);
      onAccountDeleted();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "账户删除失败");
      setBusyAction(null);
    }
  }

  return (
    <main className="account-page">
      <header className="account-heading">
        <p>账户与数据</p>
        <h1>管理你的登录安全和私人数据</h1>
        <span>{user.email}</span>
      </header>

      {feedback ? <p className="account-feedback" role="status">{feedback}</p> : null}
      {error ? <p className="form-error" role="alert">{error}</p> : null}

      <section className="account-section" aria-labelledby="password-heading">
        <div>
          <h2 id="password-heading">修改密码</h2>
          <p>保存后，其他设备上的会话会立即失效，当前设备保持登录。</p>
        </div>
        <form className="account-form" onSubmit={(event) => void handlePasswordChange(event)}>
          <label>
            当前密码
            <input
              autoComplete="current-password"
              disabled={busyAction !== null}
              minLength={8}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              type="password"
              value={currentPassword}
            />
          </label>
          <label>
            新密码
            <input
              autoComplete="new-password"
              disabled={busyAction !== null}
              minLength={8}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              type="password"
              value={newPassword}
            />
          </label>
          <button
            className="primary-button"
            disabled={busyAction !== null}
            type="submit"
          >
            {busyAction === "password" ? "正在更新…" : "更新密码"}
          </button>
        </form>
      </section>

      <section className="account-section" aria-labelledby="export-heading">
        <div>
          <h2 id="export-heading">导出个人数据</h2>
          <p>下载账户资料、私有角色、对话和记忆的 JSON 文件。</p>
        </div>
        <button
          className="secondary-button"
          disabled={busyAction !== null}
          onClick={() => void handleExport()}
          type="button"
        >
          {busyAction === "export" ? "正在整理…" : "下载数据"}
        </button>
      </section>

      <section className="account-section danger-zone" aria-labelledby="delete-heading">
        <div>
          <h2 id="delete-heading">永久删除账户</h2>
          <p>此操作会删除全部私有角色、对话和记忆，无法撤销。</p>
        </div>
        <form className="account-form account-delete-form" onSubmit={(event) => void handleDelete(event)}>
          <label>
            输入密码确认
            <input
              autoComplete="current-password"
              disabled={busyAction !== null}
              minLength={8}
              onChange={(event) => setDeletePassword(event.target.value)}
              required
              type="password"
              value={deletePassword}
            />
          </label>
          <button
            className="danger-button"
            disabled={busyAction !== null}
            type="submit"
          >
            {busyAction === "delete" ? "正在删除…" : "删除账户"}
          </button>
        </form>
      </section>
    </main>
  );
}
