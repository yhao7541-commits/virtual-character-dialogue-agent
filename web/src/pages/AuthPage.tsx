import { FormEvent, useState } from "react";

import { login } from "../api/authApi";
import type { User } from "../types";

type AuthPageProps = {
  onAuthenticated: (user: User) => void;
};

export default function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      onAuthenticated(await login({ email, password }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "登录失败，请稍后重试");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-intro" aria-labelledby="auth-title">
        <div className="brand-mark auth-brand-mark" aria-hidden="true">
          <span />
          <span />
          <span />
          <span />
          <span />
        </div>
        <p className="auth-product-name">云翎</p>
        <h1 id="auth-title">让一段关系，在持续对话中慢慢生长。</h1>
        <p>
          回到云翎身边，继续之前的对话。她会沿着共同形成的记忆，更了解你的想法与习惯。
        </p>
        <ul>
          <li>与云翎一对一聊天</li>
          <li>跨会话历史与长期记忆</li>
          <li>仅自己可见的私人空间</li>
        </ul>
      </section>

      <section className="auth-panel" aria-label="登录">
        <div className="auth-heading">
          <h2>欢迎回来</h2>
          <p>继续和云翎的对话。当前为仅限已有账号使用的私人版本。</p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit}>
          <label>
            <span>邮箱</span>
            <input
              autoComplete="email"
              disabled={loading}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="name@example.com"
              required
              type="email"
              value={email}
            />
          </label>
          <label>
            <span>密码</span>
            <input
              autoComplete="current-password"
              disabled={loading}
              minLength={8}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="至少 8 个字符"
              required
              type="password"
              value={password}
            />
          </label>
          {error ? <div className="auth-error" role="alert">{error}</div> : null}
          <button className="primary-button" disabled={loading} type="submit">
            {loading ? "正在处理…" : "进入对话"}
          </button>
        </form>

        <p className="auth-privacy">
          登录状态保存在安全 Cookie 中，前端不会读取或保存会话令牌。
        </p>
      </section>
    </main>
  );
}
