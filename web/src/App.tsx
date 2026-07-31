import { useEffect, useState } from "react";

import { getCurrentUser, logout } from "./api/authApi";
import ChatPage from "./pages/ChatPage";
import AuthPage from "./pages/AuthPage";
import AccountPage from "./pages/AccountPage";
import HarnessPage from "./pages/HarnessPage";
import MemoryPage from "./pages/MemoryPage";
import type { User } from "./types";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [view, setView] = useState<"chat" | "memory" | "account" | "harness">("chat");
  const [developerMode, setDeveloperMode] = useState(
    () => window.localStorage.getItem("developerMode") === "true",
  );

  useEffect(() => {
    let active = true;
    getCurrentUser()
      .then((currentUser) => {
        if (active) {
          setUser(currentUser);
        }
      })
      .catch(() => {
        if (active) {
          setUser(null);
        }
      })
      .finally(() => {
        if (active) {
          setSessionLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  function toggleDeveloperMode() {
    setDeveloperMode((current) => {
      const next = !current;
      window.localStorage.setItem("developerMode", String(next));
      if (!next) {
        setView((currentView) => currentView === "harness" ? "chat" : currentView);
      }
      return next;
    });
  }

  async function handleLogout() {
    try {
      await logout();
    } finally {
      setUser(null);
      setView("chat");
    }
  }

  if (sessionLoading) {
    return (
      <main className="session-loading" aria-label="正在恢复登录状态">
        <div className="session-loading-mark" aria-hidden="true" />
        <p>正在恢复你的角色空间…</p>
      </main>
    );
  }

  if (!user) {
    return <AuthPage onAuthenticated={setUser} />;
  }

  return (
    <div className="product-app">
      <nav className="app-nav" aria-label="应用导航">
        <div className="app-nav-main">
          <button
            className={view === "chat" ? "active" : ""}
            onClick={() => setView("chat")}
            type="button"
          >
            对话
          </button>
          <button
            className={view === "memory" ? "active" : ""}
            onClick={() => setView("memory")}
            type="button"
          >
            记忆
          </button>
          <button
            className={view === "account" ? "active" : ""}
            onClick={() => setView("account")}
            type="button"
          >
            账户
          </button>
          {developerMode ? (
            <button
              className={view === "harness" ? "active" : ""}
              onClick={() => setView("harness")}
              type="button"
            >
              评测
            </button>
          ) : null}
        </div>
        <div className="account-menu">
          <span title={user.email}>{user.email}</span>
          <button
            aria-pressed={developerMode}
            className={developerMode ? "active" : ""}
            onClick={toggleDeveloperMode}
            type="button"
          >
            {developerMode ? "关闭开发模式" : "开发模式"}
          </button>
          <button onClick={() => void handleLogout()} type="button">
            退出
          </button>
        </div>
      </nav>
      {view === "chat" ? (
        <ChatPage developerMode={developerMode} user={user} />
      ) : view === "memory" ? (
        <MemoryPage />
      ) : view === "account" ? (
        <AccountPage
          onAccountDeleted={() => {
            setUser(null);
            setView("chat");
          }}
          user={user}
        />
      ) : (
        <HarnessPage />
      )}
    </div>
  );
}
