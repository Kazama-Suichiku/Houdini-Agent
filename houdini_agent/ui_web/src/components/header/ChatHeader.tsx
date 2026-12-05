// 主区顶栏（Claude 式极简）：[侧栏开关] 会话标题(点击重命名) ‹ ›  ……  待确认变更 · 其它已连接软件 · Houdini 连接 · 上下文 · ⋯
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  BarChart3, Box, ChevronDown, ChevronLeft, ChevronRight, Command, Download, Eraser, FolderOpen, GitFork,
  HardDrive, Layers, MoreHorizontal, PanelLeft, PanelRight, Plus, RefreshCw, Rocket, Search, Settings, Shrink, SlidersHorizontal, Undo2,
  Check, ExternalLink,
} from "lucide-react";
import { emitLocal, onEvent } from "../../bridge";
import { useApp, useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Button, IconButton, Menu, Popover, Tooltip, cx, type MenuItem } from "../ui";
import { act, openDialog, openPanel, query, useSessions } from "../sidebar/rpc";
import { ContextIndicator } from "./ContextUsage";
import "./header.css";
import { UpdatePill } from "../update/Update";

type Lang = "zh" | "en";

export function ChatHeader({ sidebarOpen, onToggleSidebar }: { sidebarOpen: boolean; onToggleSidebar: () => void }) {
  const lang = useLang();
  const hasWindow = useApp((s) => !!s.win);
  const empty = useApp((s) => s.rows.length === 0);
  const canBack = !!useCtl<boolean>("canGoBack");
  const canFwd = !!useCtl<boolean>("canGoForward");
  const sessions = useSessions();
  const active = sessions.find((s) => s.active);

  return (
    <header className="ch">
      <div className="ch-left">
        {!sidebarOpen && !hasWindow && (
          <IconButton icon={<PanelLeft />} label={t(lang, "展开侧栏", "Open sidebar")} shortcut="Ctrl+B" side="bottom"
            onClick={onToggleSidebar} />
        )}
        {!sidebarOpen && (
          <IconButton icon={<Plus />} label={t(lang, "新对话", "New chat")} shortcut="Ctrl+Shift+O" side="bottom"
            onClick={() => act("newSession")} />
        )}
        <div className="ch-nav">
          <IconButton size="sm" icon={<ChevronLeft />} label={t(lang, "后退", "Back")} side="bottom" disabled={!canBack}
            onClick={() => act("navSessionBack")} />
          <IconButton size="sm" icon={<ChevronRight />} label={t(lang, "前进", "Forward")} side="bottom" disabled={!canFwd}
            onClick={() => act("navSessionForward")} />
        </div>
        {active && !empty && <TitleButton lang={lang} idx={active.idx} title={active.title || t(lang, "新对话", "New chat")} />}
      </div>
      <div className="ch-right">
        {!sidebarOpen && <UpdatePill />}
        <PendingOps lang={lang} />
        <AppChips lang={lang} />
        <HoudiniChip lang={lang} />
        {!empty && <ContextIndicator />}
        <PanelsButton lang={lang} />
        <OverflowMenu lang={lang} empty={empty} />
      </div>
    </header>
  );
}

/* ---------- 场景面板（常驻入口，Ctrl+Shift+P） ---------- */

function PanelsButton({ lang }: { lang: Lang }) {
  const [on, setOn] = useState(false);
  useEffect(() => onEvent((ev) => {
    if (ev.kind === "ui:panel-state") {
      const d = (ev.data || {}) as { open?: boolean; name?: string };
      setOn(!!d.open && d.name === "panels");
    }
  }), []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && !e.altKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        openPanel("panels", { toggle: true });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <IconButton icon={<SlidersHorizontal />} label={t(lang, "场景面板", "Scene panels")} shortcut="Ctrl+Shift+P" side="bottom"
      active={on} onClick={() => openPanel("panels", { toggle: true })} />
  );
}

/* ---------- 标题（点击重命名） ---------- */

function TitleButton({ lang, idx, title }: { lang: Lang; idx: number; title: string }) {
  const [editing, setEditing] = useState(false);
  const [v, setV] = useState(title);
  const ref = useRef<HTMLInputElement>(null);
  const done = useRef(false);
  useEffect(() => {
    if (!editing) return;
    done.current = false;
    setV(title);
    requestAnimationFrame(() => {
      ref.current?.focus();
      ref.current?.select();
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);
  const finish = (save: boolean) => {
    if (done.current) return;
    done.current = true;
    setEditing(false);
    const nv = v.trim();
    if (save && nv && nv !== title) act("renameSession", idx, nv);
  };
  if (editing) {
    return (
      <input ref={ref} className="ch-title-input" value={v} onChange={(e) => setV(e.target.value)}
        onBlur={() => finish(true)}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Enter") finish(true);
          else if (e.key === "Escape") finish(false);
        }} />
    );
  }
  return (
    <Tooltip label={t(lang, "点击重命名", "Click to rename")} side="bottom">
      <button className="ch-title" onClick={() => setEditing(true)}>
        <span>{title}</span>
      </button>
    </Tooltip>
  );
}

/* ---------- 待确认的场景变更 ---------- */

function PendingOps({ lang }: { lang: Lang }) {
  const n = Number(useCtl<number>("pendingOps")) || 0;
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (n <= 0) return null;
  return (
    <>
      <Tooltip label={t(lang, "待确认的场景变更", "Pending scene changes")} side="bottom">
        <button className={cx("ch-ops", open && "is-open")} onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); }}>
          <span className="ch-ops-pm">±</span>
          <span>{n}</span>
        </button>
      </Tooltip>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement="bottom-end" className="ch-ops-pop">
        <div className="ch-ops-body">
          <div className="ch-ops-title">{n} {t(lang, "个场景操作待确认", n === 1 ? "scene operation pending" : "scene operations pending")}</div>
          <div className="ch-ops-hint">
            {t(lang, "保留会写入撤销历史之外；撤销会回滚 Agent 在 Houdini 里做的这些修改。",
              "Keep accepts the changes; Undo rolls back what the agent did in Houdini.")}
          </div>
          <div className="ch-ops-btns">
            <Button size="sm" variant="ghost" onClick={() => { setOpen(false); openPanel("inspector"); }}>
              {t(lang, "查看详情", "Review")}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => { setOpen(false); act("undoAll"); }}>
              <Undo2 size={13} /> {t(lang, "全部撤销", "Undo all")}
            </Button>
            <Button size="sm" variant="primary" onClick={() => { setOpen(false); act("keepAll"); }}>
              <Check size={13} /> {t(lang, "全部保留", "Keep all")}
            </Button>
          </div>
        </div>
      </Popover>
    </>
  );
}

/* ---------- Houdini 连接 / 实例切换 ---------- */

interface ConnectedApp { id: string; name: string; label: string }

/** Houdini 之外已连接的软件（插件：Unreal Engine…）：每个一枚状态胶囊，连上才出现 */
function AppChips({ lang }: { lang: Lang }) {
  const apps = (useCtl<ConnectedApp[]>("connectedApps") || []).filter((a) => a && a.id !== "houdini");
  if (!apps.length) return null;
  return (
    <>
      {apps.map((a) => (
        <Tooltip key={a.id} side="bottom" label={t(lang, `已连接 ${a.name}：Agent 可以直接操作它`, `${a.name} connected: the agent can work in it`)}>
          <span className="ch-hou ch-app is-on">
            <span className="ch-hou-dot" />
            <span className="ch-hou-label">{a.label || a.name}</span>
          </span>
        </Tooltip>
      ))}
    </>
  );
}

interface InstItem { label?: string; val?: string; checked?: boolean; sep?: boolean }

function HoudiniChip({ lang }: { lang: Lang }) {
  const connected = !!useCtl<boolean>("houdiniConnected");
  const label = useCtl<string>("activeInstanceLabel") || "";
  const count = Number(useCtl<number>("houdiniInstanceCount")) || 0;
  const scenePath = useCtl<string>("scenePath") || "";
  const selection = useCtl<string>("sceneSelection") || "";
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<InstItem[]>([]);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);

  const load = () => query<InstItem[]>("houdiniInstanceItems").then((r) => setItems(Array.isArray(r) ? r : [])).catch(() => {});
  useEffect(() => {
    if (open) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, label, count]);

  const instances = items.filter((i) => !i.sep && i.val && !i.val.startsWith("__"));
  const pick = (val: string) => {
    setOpen(false);
    act("selectHoudiniInstance", val);
  };
  return (
    <>
      <button className={cx("ch-hou", connected && "is-on", open && "is-open")}
        onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); }}>
        <span className="ch-hou-dot" />
        <span className="ch-hou-label">{connected && label ? label : t(lang, "未连接 Houdini", "Houdini offline")}</span>
        {count > 1 && <span className="ch-hou-count">{count}</span>}
        <ChevronDown className="ch-hou-chev" />
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement="bottom-end" className="ch-hou-pop">
        <div className="ch-hou-head">
          <span>{t(lang, "Houdini 实例", "Houdini instances")}</span>
          <IconButton size="sm" icon={<RefreshCw />} label={t(lang, "刷新实例列表", "Refresh instances")}
            onClick={() => { act("selectHoudiniInstance", "__refresh__"); window.setTimeout(load, 800); }} />
        </div>
        {connected && (scenePath || selection) && (
          <div className="ch-hou-scene">
            <span className="ch-hou-path">{scenePath}</span>
            {selection && <span className="ch-hou-sel">· {selection}</span>}
            <button className="ch-hou-scene-btn" onClick={() => act("refreshContext")}>{t(lang, "刷新", "Refresh")}</button>
          </div>
        )}
        <div className="ui-menu">
          {instances.length === 0 ? (
            <div className="ch-hou-empty">{t(lang, "没有已连接的 Houdini 实例", "No connected Houdini instances")}</div>
          ) : instances.map((it) => (
            <button key={it.val} className={cx("ui-menu-item", it.checked && "is-checked")} onClick={() => pick(it.val!)}>
              <span className="ui-menu-icon"><span className={cx("ch-hou-idot", it.checked && "is-on")} /></span>
              <span className="ui-menu-label">{it.label}<span className="ui-menu-hint">:{it.val}</span></span>
              <span className="ui-menu-check">{it.checked ? "✓" : ""}</span>
            </button>
          ))}
          <div className="ui-menu-sep" />
          <button className="ui-menu-item" onClick={() => pick("__launch__")}>
            <span className="ui-menu-icon"><Rocket /></span>
            <span className="ui-menu-label">{t(lang, "启动另一个 Houdini…", "Launch another Houdini…")}</span>
          </button>
          {!connected && (
            <button className="ui-menu-item" onClick={() => { setOpen(false); openDialog("houdini-picker"); }}>
              <span className="ui-menu-icon"><ExternalLink /></span>
              <span className="ui-menu-label">{t(lang, "选择要连接的 Houdini…", "Choose a Houdini to connect…")}</span>
            </button>
          )}
          <button className="ui-menu-item" onClick={() => { setOpen(false); act("openHipFolder"); }}>
            <span className="ui-menu-icon"><FolderOpen /></span>
            <span className="ui-menu-label">{t(lang, "打开 .hip 工程目录", "Open .hip folder")}</span>
          </button>
        </div>
      </Popover>
    </>
  );
}

/* ---------- ⋯ 菜单 ---------- */

const OVERFLOW_ICONS: Record<string, ReactNode> = {
  settings: <Settings />, library: <Box />, export: <Download />, tokens: <BarChart3 />, optimize: <Shrink />,
  cache: <HardDrive />, clear: <Eraser />,
};

function OverflowMenu({ lang, empty }: { lang: Lang; empty: boolean }) {
  const [open, setOpen] = useState(false);
  const [base, setBase] = useState<{ label?: string; val?: string; sep?: boolean }[]>([]);
  const [meshy, setMeshy] = useState<{ label?: string; val?: string; sep?: boolean }[]>([]);
  const hasWindow = useApp((s) => !!s.win);
  const miniMode = !!useApp((s) => s.win?.miniMode);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (!open) return;
    query("overflowItems").then((r) => setBase(Array.isArray(r) ? r : [])).catch(() => {});
    query("meshyMenuItems").then((r) => setMeshy(Array.isArray(r) ? r : [])).catch(() => {});
  }, [open, lang]);

  const items: MenuItem[] = [];
  base.forEach((it, i) => {
    if (it.sep) {
      items.push({ key: "s" + i, label: "", separator: true });
      return;
    }
    const v = it.val || "";
    const onSelect = () => {
      if (v === "settings") openDialog("settings");
      else if (v === "library") openPanel("library");
      else if (v === "tokens") openDialog("token");
      else act("menuAction", v);
    };
    items.push({ key: v, label: it.label, icon: OVERFLOW_ICONS[v], danger: v === "clear",
      disabled: empty && (v === "export" || v === "clear" || v === "optimize"), onSelect });
    if (v === "settings") {
      items.push({ key: "palette", label: t(lang, "命令面板", "Command palette"), icon: <Command />, shortcut: "Ctrl+K",
        onSelect: () => emitLocal("ui:open-palette", {}) });
      items.push({ key: "find", label: t(lang, "会话内查找", "Find in chat"), icon: <Search />, shortcut: "Ctrl+F",
        disabled: empty, onSelect: () => emitLocal("ui:toggle-find", {}) });
      items.push({ key: "fork", label: t(lang, "分叉当前会话", "Fork this chat"), icon: <GitFork />, disabled: empty,
        onSelect: () => act("forkSession", -1) });
      items.push({ key: "inspector", label: t(lang, "环境与任务面板", "Environment & tasks panel"), icon: <PanelRight />,
        onSelect: () => openPanel("inspector") });
    }
  });
  if (meshy.length) {
    items.push({ key: "mh", label: "", separator: true });
    items.push({ key: "mh-h", label: "Meshy", header: true });
    meshy.forEach((m, i) => {
      if (m.sep) return;
      items.push({ key: "m" + i, label: m.label, icon: m.val === "apikey" ? <Layers /> : <ExternalLink />,
        onSelect: () => (m.val === "apikey" ? act("openMeshyLogin") : act("openMeshy", m.val)) });
    });
  }
  if (hasWindow) {
    items.push({ key: "wh", label: "", separator: true });
    items.push({ key: "mini", label: miniMode ? t(lang, "恢复完整窗口", "Restore full window") : t(lang, "迷你侧边停靠", "Mini side dock"),
      icon: <PanelRight />, onSelect: () => import("../../bridge").then((b) => b.callWindow("toggleMiniMode")) });
  }

  return (
    <>
      <IconButton icon={<MoreHorizontal />} label={t(lang, "更多", "More")} side="bottom" active={open}
        onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); }} />
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement="bottom-end" className="ch-more-pop">
        <Menu items={items} onClose={() => setOpen(false)} />
      </Popover>
    </>
  );
}
