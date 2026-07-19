import { FormEvent, useState } from "react";

import { register } from "../api/authApi";
import { setAuth } from "../stores/authStore";
import { ProductAccountShell } from "./LoginPage";

const TERMS_VERSION = "2026-07-17";
const PRIVACY_VERSION = "2026-07-17";

type RegisterPageProps = {
  onShowLogin: () => void;
};

export default function RegisterPage({ onShowLogin }: RegisterPageProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [adultConfirmed, setAdultConfirmed] = useState(false);
  const [policiesConfirmed, setPoliciesConfirmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!adultConfirmed || !policiesConfirmed) {
      setError("请确认你已成年，并同意服务条款和隐私政策。");
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      setAuth(await register({
        email,
        password,
        adult_confirmed: adultConfirmed,
        terms_version: TERMS_VERSION,
        privacy_version: PRIVACY_VERSION,
        invite_code: inviteCode.trim() || undefined
      }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "注册失败，请稍后重试。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ProductAccountShell eyebrow="先建立安全、清楚的陪伴边界" title="创建 AI 陪伴账户">
      <p className="product-intro">
        注册后将先选择你需要的陪伴方式。当前仅开放成年人使用。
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
            autoComplete="new-password"
            minLength={10}
            onChange={(event) => setPassword(event.target.value)}
            required
            type="password"
            value={password}
          />
          <span className="field-hint">至少 10 个字符</span>
        </label>
        <label>
          邀请码（选填）
          <input
            autoComplete="off"
            onChange={(event) => setInviteCode(event.target.value)}
            value={inviteCode}
          />
        </label>
        <label className="product-checkbox">
          <input
            checked={adultConfirmed}
            name="adult_confirmed"
            onChange={(event) => setAdultConfirmed(event.target.checked)}
            type="checkbox"
          />
          <span>我已年满18周岁</span>
        </label>
        <label className="product-checkbox">
          <input
            checked={policiesConfirmed}
            onChange={(event) => setPoliciesConfirmed(event.target.checked)}
            type="checkbox"
          />
          <span>我同意服务条款和隐私政策</span>
        </label>
        <input name="terms_version" type="hidden" value={TERMS_VERSION} />
        <input name="privacy_version" type="hidden" value={PRIVACY_VERSION} />
        {error ? (
          <p className="product-error" aria-live="polite">
            {error}
          </p>
        ) : null}
        <button
          className="product-primary-button"
          disabled={submitting || !adultConfirmed || !policiesConfirmed}
          type="submit"
        >
          {submitting ? "正在创建…" : "创建账户"}
        </button>
      </form>
      <p className="product-switch">
        已有账户？
        <button disabled={submitting} onClick={onShowLogin} type="button">
          返回登录
        </button>
      </p>
    </ProductAccountShell>
  );
}
