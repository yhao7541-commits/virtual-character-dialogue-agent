import { useState } from "react";

import { logout } from "../api/authApi";
import { clearAuth } from "../stores/authStore";
import type { AuthUser, SupportPreference } from "../types";

const PREFERENCE_LABELS: Record<SupportPreference, string> = {
  listen: "安静倾听",
  comfort: "温和安慰",
  problem_solve: "一起理清问题"
};

type ProductHomePageProps = {
  user: AuthUser;
};

export default function ProductHomePage({ user }: ProductHomePageProps) {
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleLogout() {
    setError(null);
    setLoggingOut(true);
    try {
      await logout();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "退出失败，请稍后重试。");
    } finally {
      clearAuth();
      setLoggingOut(false);
    }
  }

  return (
    <main className="product-page product-home-page">
      <section className="product-home-card">
        <div className="product-home-header">
          <div>
            <p className="product-eyebrow">你的 AI 陪伴空间</p>
            <h1>账户基础已就绪，消费端陪伴聊天将在下一阶段接入</h1>
          </div>
          <span className="account-ready-badge">账户已就绪</span>
        </div>
        <p className="product-intro">
          这一版本先确保账户、身份确认与陪伴偏好安全可用，不会用开发调试功能冒充正式聊天体验。
        </p>
        <dl className="account-summary">
          <div>
            <dt>登录邮箱</dt>
            <dd>{user.email}</dd>
          </div>
          <div>
            <dt>陪伴偏好</dt>
            <dd>
              {user.support_preference
                ? PREFERENCE_LABELS[user.support_preference]
                : "尚未选择"}
            </dd>
          </div>
          <div>
            <dt>新用户引导</dt>
            <dd>{user.onboarding_complete ? "已完成" : "待完成"}</dd>
          </div>
        </dl>
        {error ? (
          <p className="product-error" aria-live="polite">
            {error}
          </p>
        ) : null}
        <button
          className="product-secondary-button"
          disabled={loggingOut}
          onClick={handleLogout}
          type="button"
        >
          {loggingOut ? "正在退出…" : "退出登录"}
        </button>
      </section>
    </main>
  );
}
