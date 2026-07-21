import { FormEvent, useState } from "react";
import type { ReactNode } from "react";

import { login } from "../api/authApi";
import { setAuth } from "../stores/authStore";

type LoginPageProps = {
  onShowRegister: () => void;
};

export default function LoginPage({ onShowRegister }: LoginPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      setAuth(await login({ email, password }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "登录失败，请稍后重试。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ProductAccountShell
      formLabel="登录"
      title="欢迎回来"
    >
      <p className="product-intro">
        回到属于你的安静对话。你的角色名字、陪伴偏好和已确认记忆都会保留。
      </p>
      <form className="product-form" onSubmit={handleSubmit}>
        <label>
          邮箱
          <input
            autoComplete="email"
            onChange={(event) => setEmail(event.target.value)}
            required
            type="email"
            value={email}
          />
        </label>
        <label>
          密码
          <input
            autoComplete="current-password"
            onChange={(event) => setPassword(event.target.value)}
            required
            type="password"
            value={password}
          />
        </label>
        {error ? (
          <p className="product-error" aria-live="polite">
            {error}
          </p>
        ) : null}
        <button className="product-primary-button" disabled={submitting} type="submit">
          {submitting ? "正在登录…" : "登录"}
        </button>
      </form>
      <p className="product-switch">
        还没有账户？
        <button disabled={submitting} onClick={onShowRegister} type="button">
          创建账户
        </button>
      </p>
    </ProductAccountShell>
  );
}

type ProductAccountShellProps = {
  children: ReactNode;
  formLabel: string;
  title: string;
};

export function ProductAccountShell({
  children,
  formLabel,
  title
}: ProductAccountShellProps) {
  return (
    <main className="account-page" data-product-shell>
      <section aria-label="星夜低语" className="account-atmosphere">
        <div className="account-brand">
          <span aria-hidden="true">星</span>
          <strong>星夜低语</strong>
        </div>
        <div className="account-atmosphere__copy">
          <h2>夜深了，也可以慢慢说。</h2>
          <p>一个安静、可信的 AI 陪伴空间。先听你说，再一起决定是否需要建议。</p>
        </div>
        <p className="account-boundary">AI 陪伴，不是真人，也不替代心理咨询或紧急服务。</p>
      </section>
      <section aria-label={formLabel} className="account-form-panel">
        <div className="account-form-panel__inner">
          <h1>{title}</h1>
          {children}
        </div>
      </section>
    </main>
  );
}
