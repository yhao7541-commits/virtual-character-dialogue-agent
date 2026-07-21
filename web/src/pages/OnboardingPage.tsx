import { FormEvent, useState } from "react";

import { completeOnboarding } from "../api/authApi";
import { setAuthUser } from "../stores/authStore";
import type { SupportPreference } from "../types";
import {
  normalizeCompanionName,
  validateCompanionName
} from "../utils/companionName";

const PREFERENCES: Array<{
  description: string;
  label: string;
  value: SupportPreference;
}> = [
  {
    value: "listen",
    label: "安静倾听",
    description: "先接住你的表达，少给建议，多听你说。"
  },
  {
    value: "comfort",
    label: "温和安慰",
    description: "在你需要时，给出共情、鼓励和情绪支持。"
  },
  {
    value: "problem_solve",
    label: "一起理清问题",
    description: "陪你拆解困扰，寻找下一步可行动的小选择。"
  }
];

export default function OnboardingPage() {
  const [companionName, setCompanionName] = useState("");
  const [preference, setPreference] = useState<SupportPreference | null>(null);
  const [aiAcknowledged, setAiAcknowledged] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nameError = error && validateCompanionName(companionName) ? error : null;
  const previewName = normalizeCompanionName(companionName);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const companionNameError = validateCompanionName(companionName);
    if (companionNameError) {
      setError(companionNameError);
      return;
    }
    if (!preference || !aiAcknowledged) {
      setError("请选择陪伴偏好，并确认你了解 AI 的身份与服务边界。");
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      setAuthUser(await completeOnboarding({
        companion_name: normalizeCompanionName(companionName),
        support_preference: preference,
        ai_disclosure_acknowledged: aiAcknowledged
      }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "设置未完成，请稍后重试。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="product-page product-onboarding-page" data-product-shell>
      <section className="product-onboarding-card">
        <p className="product-eyebrow">开始之前</p>
        <h1>认识你的陪伴者</h1>
        <p className="product-intro">在同一页完成三个选择，之后随时可以修改角色名字。</p>
        <form className="product-form" onSubmit={handleSubmit}>
          <section className="onboarding-step" aria-labelledby="ai-identity-title">
            <div className="onboarding-step__heading">
              <span aria-hidden="true">1</span>
              <h2 id="ai-identity-title">确认 AI 身份</h2>
            </div>
            <div className="ai-disclosure">
              <strong>AI陪伴，不是真人</strong>
              <p>
                它可以陪你倾诉与梳理日常感受，但不是心理咨询或紧急服务。遇到现实危险或紧急情况时，请优先联系当地紧急服务与可信赖的人。
              </p>
            </div>
            <label className="product-checkbox disclosure-checkbox">
              <input
                checked={aiAcknowledged}
                name="ai_disclosure_acknowledged"
                onChange={(event) => setAiAcknowledged(event.target.checked)}
                type="checkbox"
              />
              <span>我了解正在与 AI 互动，并理解上述服务边界</span>
            </label>
          </section>
          <section className="onboarding-step" aria-labelledby="companion-name-title">
            <div className="onboarding-step__heading">
              <span aria-hidden="true">2</span>
              <h2 id="companion-name-title">给角色起个名字</h2>
            </div>
            <label>
              给你的陪伴者起个名字
              <input
                aria-describedby={nameError ? "companion-name-error" : undefined}
                aria-invalid={nameError ? "true" : undefined}
                autoComplete="off"
                name="companion_name"
                onChange={(event) => {
                  setCompanionName(event.target.value);
                  setError(null);
                }}
                placeholder="例如：晚星"
                type="text"
                value={companionName}
              />
              {nameError ? (
                <span className="field-error" id="companion-name-error">{nameError}</span>
              ) : null}
            </label>
            {previewName && !validateCompanionName(companionName) ? (
              <div className="companion-name-preview" aria-live="polite">
                <span aria-hidden="true">{Array.from(previewName)[0]}</span>
                <p><strong>{previewName}</strong> 会这样陪你说话</p>
              </div>
            ) : null}
          </section>
          <fieldset className="preference-fieldset onboarding-step">
            <legend><span aria-hidden="true">3</span> 选择陪伴方式</legend>
            <div className="preference-grid">
              {PREFERENCES.map((item) => (
                <label
                  className={`preference-card ${preference === item.value ? "selected" : ""}`}
                  key={item.value}
                >
                  <input
                    checked={preference === item.value}
                    name="support_preference"
                    onChange={() => setPreference(item.value)}
                    type="radio"
                    value={item.value}
                  />
                  <span>
                    <strong>{item.label}</strong>
                    <small>{item.description}</small>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          {error && !nameError ? (
            <p className="product-error" aria-live="polite">
              {error}
            </p>
          ) : null}
          <button
            className="product-primary-button"
            disabled={submitting || !preference || !aiAcknowledged}
            type="submit"
          >
            {submitting ? "正在保存…" : "保存并进入"}
          </button>
        </form>
      </section>
    </main>
  );
}
