import { FormEvent, useState } from "react";

import { login, register } from "../api/authApi";
import type { User } from "../types";

type AuthPageProps = {
  onAuthenticated: (user: User) => void;
};

export default function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const action = mode === "login" ? login : register;
      onAuthenticated(await action({ email, password }));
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
        <p className="auth-product-name">角色回声</p>
        <h1 id="auth-title">为每个角色，保留一段独立而连续的对话。</h1>
        <p>
          创建你的私人角色，随时回到之前的会话。角色之间的聊天和记忆彼此隔离。
        </p>
        <ul>
          <li>一对一角色聊天</li>
          <li>跨会话历史与长期记忆</li>
          <li>仅自己可见的私人角色</li>
        </ul>
      </section>

      <section className="auth-panel" aria-label={mode === "login" ? "登录" : "注册"}>
        <div className="auth-mode" role="tablist" aria-label="账号操作">
          <button
            aria-selected={mode === "login"}
            className={mode === "login" ? "active" : ""}
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            role="tab"
            type="button"
          >
            登录
          </button>
          <button
            aria-selected={mode === "register"}
            className={mode === "register" ? "active" : ""}
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            role="tab"
            type="button"
          >
            注册
          </button>
        </div>

        <div className="auth-heading">
          <h2>{mode === "login" ? "欢迎回来" : "创建账号"}</h2>
          <p>
            {mode === "login"
              ? "继续你的角色对话。"
              : "首版仅需邮箱和密码，不收集额外资料。"}
          </p>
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
              autoComplete={mode === "login" ? "current-password" : "new-password"}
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
            {loading ? "正在处理…" : mode === "login" ? "进入对话" : "创建并进入"}
          </button>
        </form>

        <p className="auth-privacy">
          登录状态保存在安全 Cookie 中，前端不会读取或保存会话令牌。
        </p>
      </section>
    </main>
  );
}
