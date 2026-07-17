import { useState } from "react";

import ChatPage from "./pages/ChatPage";
import HarnessPage from "./pages/HarnessPage";

export default function App() {
  const [view, setView] = useState<"chat" | "harness">("chat");

  return (
    <>
      <nav className="app-nav" aria-label="应用视图">
        <button
          className={view === "chat" ? "active" : ""}
          onClick={() => setView("chat")}
          type="button"
        >
          对话
        </button>
        <button
          className={view === "harness" ? "active" : ""}
          onClick={() => setView("harness")}
          type="button"
        >
          评测
        </button>
      </nav>
      {view === "chat" ? <ChatPage /> : <HarnessPage />}
    </>
  );
}
