import { useEffect, useState } from "react";
import { useApp } from "./store";
import { useSignal } from "./hooks";
import { ToastHost, pushToast, Spinner } from "./components/ui";
import { Titlebar } from "./components/shell/Titlebar";
import { Sidebar } from "./components/sidebar/Sidebar";
import { ChatHeader } from "./components/header/ChatHeader";
import { Transcript } from "./components/transcript/Transcript";
import { Composer } from "./components/composer/Composer";
import { EmptyHome } from "./components/home/EmptyHome";
import { SidePanel } from "./components/panels/SidePanel";
import { DialogsHost } from "./components/dialogs/DialogsHost";
import { CommandPalette } from "./components/palette/CommandPalette";

/** 窄窗（< 860px，Houdini 内的停靠面板常见宽度）：侧栏默认收起，打开时作为浮层抽屉 */
const NARROW = "(max-width: 860px)";

function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches);
  useEffect(() => {
    const mq = window.matchMedia(NARROW);
    const on = () => setNarrow(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return narrow;
}

export function App() {
  const ready = useApp((s) => s.ready);
  const hasWindow = useApp((s) => !!s.win);
  const empty = useApp((s) => s.rows.length === 0);
  const narrow = useNarrow();
  const [sidebarOpen, setSidebarOpen] = useState(() => !window.matchMedia(NARROW).matches);
  const toggleSidebar = () => setSidebarOpen((o) => !o);

  // 进入窄窗时收起侧栏，回到宽窗时恢复停靠
  useEffect(() => setSidebarOpen(!narrow), [narrow]);
  // 窄窗下切换会话后自动收起抽屉
  useSignal("sessionsChanged", () => narrow && setSidebarOpen(false));
  useSignal("toast", (text: string) => pushToast(String(text)));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b" && !e.shiftKey) {
        e.preventDefault();
        toggleSidebar();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (!ready) {
    return (
      <div className="app-loading">
        <Spinner size={20} />
      </div>
    );
  }
  return (
    <div className="app">
      {hasWindow && <Titlebar sidebarOpen={sidebarOpen} onToggleSidebar={toggleSidebar} />}
      <div className={narrow ? "app-body is-narrow" : "app-body"}>
        {sidebarOpen && <Sidebar onCollapse={() => setSidebarOpen(false)} />}
        {sidebarOpen && narrow && <div className="app-scrim" onClick={() => setSidebarOpen(false)} />}
        <main className="app-main">
          <ChatHeader sidebarOpen={sidebarOpen && !narrow} onToggleSidebar={toggleSidebar} />
          {empty ? <EmptyHome /> : (
            <>
              <Transcript />
              <Composer />
            </>
          )}
        </main>
        <SidePanel />
      </div>
      <DialogsHost />
      <CommandPalette />
      <ToastHost />
    </div>
  );
}
