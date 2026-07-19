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
      eyebrow="给忙碌生活一个安静出口"
      title="欢迎回到你的 AI 陪伴空间"
    >
      <p className="product-intro">
        这是面向日常倾诉与情绪陪伴的 AI 产品。你可以先完成账户设置，陪伴聊天将在下一阶段接入。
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
  eyebrow: string;
  title: string;
};

export function ProductAccountShell({
  children,
  eyebrow,
  title
}: ProductAccountShellProps) {
  return (
    <main className="product-page">
      <section className="product-auth-card">
        <div className="product-brand-mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <p className="product-eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        {children}
      </section>
    </main>
  );
}
