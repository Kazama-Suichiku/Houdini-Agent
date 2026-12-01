import { useEffect, useState } from "react";
import { useApp, useCtl } from "./store";
import { useSignal } from "./hooks";
import { ToastHost, pushToast, Spinner } from "./components/ui";
import { Titlebar } from "./components/shell/Titlebar";
import { Sidebar } from "./components/sidebar/Sidebar";
import { ChatHeader } from "./components/header/ChatHeader";
import { Transcript } from "./components/transcript/Transcript";
import { Composer } from "./components/composer/Composer";
import { SidePanel } from "./components/panels/SidePanel";
import { DialogsHost } from "./components/dialogs/DialogsHost";
import { CommandPalette } from "./components/palette/CommandPalette";

/** 把 Controller 的外观设置映射到 <html data-*>（theme.css 据此切换令牌） */
function ThemeSync() {
  const appTheme = useCtl<string>("appTheme") || "graphite";
  const accent = useCtl<string>("accentKey") || "clay";
  const font = useCtl<string>("fontFamilyKey") || "editorial";
  const density = useCtl<string>("densityKey") || "standard";
  const scale = useCtl<number>("fontScale") || 1;
  useEffect(() => {
    const r = document.documentElement;
    const light = appTheme === "day";
    r.dataset.theme = light ? "light" : "dark";
    r.dataset.tone = light ? "" : appTheme;
    r.dataset.accent = accent;
    r.dataset.font = font;
    r.dataset.density = density;
    r.style.setProperty("--scale", String(scale));
  }, [appTheme, accent, font, density, scale]);
  return null;
}

export function App() {
  const ready = useApp((s) => s.ready);
  const hasWindow = useApp((s) => !!s.win);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  useSignal("toast", (text: string) => pushToast(String(text)));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b" && !e.shiftKey) {
        e.preventDefault();
        setSidebarOpen((o) => !o);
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
      <ThemeSync />
      {hasWindow && <Titlebar sidebarOpen={sidebarOpen} onToggleSidebar={() => setSidebarOpen((o) => !o)} />}
      <div className="app-body">
        {sidebarOpen && <Sidebar onCollapse={() => setSidebarOpen(false)} />}
        <main className="app-main">
          <ChatHeader sidebarOpen={sidebarOpen} onToggleSidebar={() => setSidebarOpen((o) => !o)} />
          <Transcript />
          <Composer />
        </main>
        <SidePanel />
      </div>
      <DialogsHost />
      <CommandPalette />
      <ToastHost />
    </div>
  );
}
