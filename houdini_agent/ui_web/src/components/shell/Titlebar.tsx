// 独立 App 的无边框标题栏（嵌入 Houdini 时不渲染）。空白处按下 → 系统拖动；双击 → 最大化。
import { Minus, PanelLeft, Pin, Square, Copy, X } from "lucide-react";
import { callWindow } from "../../bridge";
import { useWin } from "../../store";
import { IconButton, cx } from "../ui";
import { t, useLang } from "../../hooks";
import "./shell.css";

export function Titlebar({ sidebarOpen, onToggleSidebar }: { sidebarOpen: boolean; onToggleSidebar: () => void }) {
  const lang = useLang();
  const maximized = useWin<boolean>("maximized");
  const pinned = useWin<boolean>("pinnedOnTop");
  const onDown = (e: React.MouseEvent) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
    callWindow("startDrag");
  };
  return (
    <div className="titlebar" onMouseDown={onDown} onDoubleClick={(e) => {
      if (!(e.target as HTMLElement).closest("button")) callWindow("toggleMaximize");
    }}>
      <div className="titlebar-left">
        <IconButton size="sm" icon={<PanelLeft />} label={sidebarOpen ? t(lang, "收起侧栏", "Close sidebar") : t(lang, "展开侧栏", "Open sidebar")}
          shortcut="Ctrl+B" side="bottom" onClick={onToggleSidebar} />
        <span className="titlebar-name">Houdini Agent</span>
      </div>
      <div className="titlebar-right">
        <IconButton size="sm" icon={<Pin />} active={!!pinned} side="bottom"
          label={pinned ? t(lang, "取消置顶", "Unpin") : t(lang, "窗口置顶", "Keep on top")}
          onClick={() => callWindow("togglePinOnTop")} />
        <button className="tb-btn" aria-label="minimize" onClick={() => callWindow("minimize")}><Minus /></button>
        <button className="tb-btn" aria-label="maximize" onClick={() => callWindow("toggleMaximize")}>
          {maximized ? <Copy /> : <Square />}
        </button>
        <button className={cx("tb-btn", "tb-close")} aria-label="close" onClick={() => callWindow("closeWindow")}><X /></button>
      </div>
    </div>
  );
}
