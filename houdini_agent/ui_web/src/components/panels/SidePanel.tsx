// 右侧面板（Claude 桌面端 artifact 面板式样）：产物 / 概览(Inspector) / 后台任务 / 值班 / Meshy 资产库。
// 打开方式：本地事件 ui:open-panel {name, toggle?, panel?}（panel = 场景面板 id / 标题）、ui:close-panel；Controller 信号
// paletteUiAction(open_panels|open_watch)；属性 libraryOpen。
// 状态变化时广播 ui:panel-state {open, name}，供顶栏按钮显示选中态。
import { useCallback, useEffect, useRef, useState } from "react";
import { Box, Gauge, ListChecks, SlidersHorizontal, Timer, X } from "lucide-react";
import { IconButton, cx } from "../ui";
import { emitLocal, onEvent } from "../../bridge";
import { useCtl } from "../../store";
import { useSignal, t, useLang } from "../../hooks";
import { rpc } from "../dialogs/rpc";
import { ScenePanelsTab } from "./ScenePanelsTab";
import { InspectorTab } from "./InspectorTab";
import { TasksTab } from "./TasksTab";
import { WatchTab } from "./WatchTab";
import { LibraryPanel } from "../library/LibraryPanel";
import "../dialogs/kit.css";
import "./panels.css";

export type PanelName = "panels" | "inspector" | "tasks" | "watch" | "library";
const ALIASES: Record<string, PanelName> = {
  panels: "panels", panel: "panels", artifacts: "panels", inspector: "inspector", overview: "inspector", context: "inspector",
  tasks: "tasks", bg: "tasks", background: "tasks", watch: "watch", schedule: "watch", library: "library", meshy: "library",
};

const WIDTH_KEY = "hagent.panelWidth";
const readWidth = () => {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY));
    return n >= 320 ? n : 0;
  } catch {
    return 0;
  }
};

export function SidePanel() {
  const lang = useLang();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<PanelName>("panels");
  const [width, setWidth] = useState(readWidth);
  const [focus, setFocus] = useState<{ id: string; n: number }>({ id: "", n: 0 });
  const libraryOpen = useCtl<boolean>("libraryOpen");
  const running = useCtl<boolean>("running");
  const pendingOps = useCtl<number>("pendingOps") || 0;
  const ref = useRef<HTMLElement>(null);

  const show = useCallback((name: PanelName) => {
    setTab(name);
    setOpen(true);
  }, []);
  const close = useCallback(() => setOpen(false), []);

  // 资产库与 Controller.libraryOpen 双向同步（Python 侧打开时同步余额与资产）
  useEffect(() => {
    if (libraryOpen) show("library");
  }, [libraryOpen, show]);
  const mounted = useRef(false);
  useEffect(() => {
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    if (libraryOpen && (!open || tab !== "library")) rpc("setLibraryOpen", false).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, tab]);

  useEffect(() => {
    emitLocal("ui:panel-state", { open, name: tab });
  }, [open, tab]);

  useEffect(() => onEvent((ev) => {
    if (ev.kind === "ui:open-panel") {
      const d = (ev.data || {}) as { name?: string; toggle?: boolean; panel?: string };
      const name = ALIASES[String(d.name || "panels")] || "panels";
      if (d.toggle && openRef.current && tabRef.current === name) {
        setOpen(false);
        return;
      }
      show(name);
      if (name === "panels" && d.panel) setFocus((f) => ({ id: String(d.panel), n: f.n + 1 }));
      if (name === "library") rpc("setLibraryOpen", true).catch(() => {});
    } else if (ev.kind === "ui:close-panel") {
      setOpen(false);
    }
  }), [show]);
  const tabRef = useRef(tab);
  tabRef.current = tab;
  const openRef = useRef(open);
  openRef.current = open;

  useSignal("paletteUiAction", (act: string) => {
    if (act === "open_panels") show("panels");
    else if (act === "open_watch") show("watch");
  });

  /* ---- resize ---- */
  const startDrag = (e: React.PointerEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = ref.current?.getBoundingClientRect().width || 480;
    const max = Math.max(360, window.innerWidth * 0.62);
    let last = startW;
    const move = (ev: PointerEvent) => {
      last = Math.round(Math.min(max, Math.max(320, startW + (startX - ev.clientX))));
      setWidth(last);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.classList.remove("sp-resizing");
      try {
        localStorage.setItem(WIDTH_KEY, String(last));
      } catch {
        /* ignore */
      }
    };
    document.body.classList.add("sp-resizing");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  if (!open) return null;
  const tabs: { k: PanelName; label: string; icon: React.ReactNode; dot?: boolean }[] = [
    { k: "panels", label: t(lang, "场景面板", "Panels"), icon: <SlidersHorizontal /> },
    { k: "inspector", label: t(lang, "概览", "Overview"), icon: <Gauge /> },
    { k: "tasks", label: t(lang, "任务", "Tasks"), icon: <ListChecks />, dot: !!running || pendingOps > 0 },
    { k: "watch", label: t(lang, "值班", "Watch"), icon: <Timer /> },
    { k: "library", label: t(lang, "资产库", "Library"), icon: <Box /> },
  ];
  return (
    <>
      <div className="sp-scrim" onClick={close} />
      <aside ref={ref} className="sp" style={width ? { width } : undefined} aria-label="side panel">
        <div className="sp-resize" onPointerDown={startDrag} onDoubleClick={() => {
          setWidth(0);
          try {
            localStorage.removeItem(WIDTH_KEY);
          } catch {
            /* ignore */
          }
        }} />
        <header className="sp-head">
          <nav className="sp-tabs" role="tablist">
            {tabs.map((x) => (
              <button key={x.k} role="tab" aria-selected={tab === x.k} className={cx("sp-tab", tab === x.k && "is-on")}
                onClick={() => {
                  setTab(x.k);
                  if (x.k === "library") rpc("setLibraryOpen", true).catch(() => {});
                }}>
                {x.icon}
                <span>{x.label}</span>
                {x.dot && <i className="sp-tab-dot" />}
              </button>
            ))}
          </nav>
          <IconButton icon={<X />} label={t(lang, "关闭面板", "Close panel")} onClick={close} />
        </header>
        <div className="sp-body">
          {tab === "panels" && <ScenePanelsTab focus={focus} />}
          {tab === "inspector" && <InspectorTab onGoto={show} />}
          {tab === "tasks" && <TasksTab />}
          {tab === "watch" && <WatchTab />}
          {tab === "library" && <LibraryPanel />}
        </div>
      </aside>
    </>
  );
}
