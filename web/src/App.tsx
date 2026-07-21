import { useEffect, useState } from "react";

import { getMe } from "./api/authApi";
import ChatPage from "./pages/ChatPage";
import HarnessPage from "./pages/HarnessPage";
import LoginPage from "./pages/LoginPage";
import OnboardingPage from "./pages/OnboardingPage";
import ProductHomePage from "./pages/ProductHomePage";
import RegisterPage from "./pages/RegisterPage";
import {
  getAccessToken,
  setAuthUser,
  useAuthState
} from "./stores/authStore";

type AppView = "product" | "chat" | "harness";
type AuthPage = "login" | "register";

const DEVELOPER_UI_ENABLED =
  import.meta.env.VITE_DEVELOPER_UI_ENABLED === "true";

export default function App() {
  const [view, setView] = useState<AppView>("product");

  return (
    <>
      {DEVELOPER_UI_ENABLED ? (
        <nav className="app-nav" aria-label="应用视图">
          <button
            className={view === "product" ? "active" : ""}
            onClick={() => setView("product")}
            type="button"
          >
            产品
          </button>
          <button
            className={view === "chat" ? "active" : ""}
            onClick={() => setView("chat")}
            type="button"
          >
            开发对话
          </button>
          <button
            className={view === "harness" ? "active" : ""}
            onClick={() => setView("harness")}
            type="button"
          >
            开发调试
          </button>
        </nav>
      ) : null}
      {view === "product" ? <ProductApp /> : null}
      {DEVELOPER_UI_ENABLED && view === "chat" ? <ChatPage /> : null}
      {DEVELOPER_UI_ENABLED && view === "harness" ? <HarnessPage /> : null}
    </>
  );
}

function ProductApp() {
  const auth = useAuthState();
  const [authPage, setAuthPage] = useState<AuthPage>("login");
  const [restoring, setRestoring] = useState(Boolean(auth.token));
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoreAttempt, setRestoreAttempt] = useState(0);

  useEffect(() => {
    if (!auth.token) {
      setRestoring(false);
      setRestoreError(null);
      return;
    }

    let active = true;
    setRestoring(true);
    setRestoreError(null);
    getMe()
      .then((user) => {
        if (active) {
          setAuthUser(user);
        }
      })
      .catch((caught) => {
        if (active && getAccessToken()) {
          setRestoreError(
            caught instanceof Error
              ? caught.message
              : "账户状态恢复失败，请稍后重试。"
          );
        }
      })
      .finally(() => {
        if (active) {
          setRestoring(false);
        }
      });

    return () => {
      active = false;
    };
  }, [auth.token, restoreAttempt]);

  if (restoring) {
    return (
      <main className="product-page product-session-state" data-product-shell>
        <section className="product-loading-card" aria-live="polite">
          <div className="product-loading-dot" aria-hidden="true" />
          <p>正在恢复你的账户状态…</p>
        </section>
      </main>
    );
  }

  if (restoreError && auth.token) {
    return (
      <main className="product-page product-session-state" data-product-shell>
        <section
          className="product-loading-card product-restore-error-card"
          aria-live="polite"
        >
          <p className="product-eyebrow">账户状态恢复失败</p>
          <p>{restoreError}</p>
          <button
            className="product-primary-button"
            onClick={() => setRestoreAttempt((attempt) => attempt + 1)}
            type="button"
          >
            重新连接
          </button>
        </section>
      </main>
    );
  }

  if (!auth.token || !auth.user) {
    return authPage === "login" ? (
      <LoginPage onShowRegister={() => setAuthPage("register")} />
    ) : (
      <RegisterPage onShowLogin={() => setAuthPage("login")} />
    );
  }

  if (!auth.user.onboarding_complete) {
    return <OnboardingPage />;
  }

  return <ProductHomePage key={auth.user.id} user={auth.user} />;
}
