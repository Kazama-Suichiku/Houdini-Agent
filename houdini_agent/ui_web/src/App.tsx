import { useEffect, useRef, useState } from "react";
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
import { UpdateDialogs } from "./components/update/Update";
import { PluginsPage } from "./components/plugins/PluginsPage";
import { ForumPage } from "./components/community/ForumPage";
import { PluginInstallHost } from "./components/plugins/InstallHost";
import { useMainView } from "./components/plugins/view";
import { useSessions } from "./components/sidebar/rpc";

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
  const view = useMainView((s) => s.view);
  // 切换 / 新建会话后回到对话视图
  const activeId = useSessions().find((s) => s.active)?.id;
  const lastActive = useRef(activeId);
  useEffect(() => {
    if (activeId && lastActive.current && activeId !== lastActive.current) useMainView.getState().backToChat();
    lastActive.current = activeId;
  }, [activeId]);
  // 宽窗：侧栏停靠，开合记忆在 dockOpen；窄窗：侧栏是抽屉，默认收起，与停靠状态互不影响
  const [dockOpen, setDockOpen] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const sidebarOpen = narrow ? drawerOpen : dockOpen;
  const narrowRef = useRef(narrow);
  narrowRef.current = narrow;
  const toggleSidebar = () => (narrowRef.current ? setDrawerOpen((o) => !o) : setDockOpen((o) => !o));
  const closeDrawer = () => setDrawerOpen(false);

  // 宽窄切换时抽屉一律收起
  useEffect(closeDrawer, [narrow]);
  // 窄窗下切换会话后自动收起抽屉
  useSignal("sessionsChanged", closeDrawer);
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
        {sidebarOpen && <Sidebar onCollapse={() => (narrow ? setDrawerOpen(false) : setDockOpen(false))} />}
        {sidebarOpen && narrow && <div className="app-scrim" onClick={closeDrawer} />}
        <main className="app-main">
          {view === "plugins" ? <PluginsPage sidebarOpen={sidebarOpen && !narrow} onToggleSidebar={toggleSidebar} />
            : view === "community" ? <ForumPage sidebarOpen={sidebarOpen && !narrow} onToggleSidebar={toggleSidebar} /> : (
            <>
              <ChatHeader sidebarOpen={sidebarOpen && !narrow} onToggleSidebar={toggleSidebar} />
              {empty ? <EmptyHome /> : (
                <>
                  <Transcript />
                  <Composer />
                </>
              )}
            </>
          )}
        </main>
        <SidePanel />
      </div>
      <DialogsHost />
      <CommandPalette />
      <PluginInstallHost />
      <UpdateDialogs />
      <ToastHost />
    </div>
  );
}
