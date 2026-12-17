// 左侧会话栏（Claude 桌面端式）：应用名 + 收起、「新对话」、搜索、导航入口、
// 置顶 / 按日期分组的最近会话（分叉子会话缩进）、底部账号行 + 设置菜单。
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Activity, Blocks, BookOpen, Box, Brain, ChevronDown, ChevronLeft, CircleHelp, ClipboardCopy, Clock, Code2, FileText,
  ExternalLink, FolderOpen, Globe, Keyboard, LogOut, MessageSquareWarning, RotateCw, ScrollText, Wrench, SlidersHorizontal, Download, FolderKanban, GitFork, Info, MoreHorizontal,
  PanelLeftClose, Pencil, Pin, PinOff, Plus, Puzzle, RefreshCw, Search, Settings, Trash2, Type, UserRound, Users, X, Zap,
} from "lucide-react";
import { callWindow } from "../../bridge";
import { useApp, useCtl } from "../../store";
import { t, useLang, useSignal } from "../../hooks";
import { BrandMark, Button, Dialog, IconButton, Menu, Popover, Spinner, Tooltip, cx, type MenuItem } from "../ui";
import { HELP_URLS, act, openDialog, openHelp, openPanel, query, sendFeedback, useSessions, type SessionItem } from "./rpc";
import "./sidebar.css";
import { UpdateCard } from "../update/Update";
import { CommunityAvatar, useCommunityAccount } from "../community/account";
import { useMainView } from "../plugins/view";
import { refreshUnread, useForumUnread } from "../community/forumApi";

type Lang = "zh" | "en";

/* ---------- 日期分组 ---------- */

/** 距上次更新的秒数（sessionItems 的 updated 是 epoch 秒） */
function ageSeconds(it: SessionItem): number {
  return it.updated ? Math.max(0, Date.now() / 1000 - it.updated) : 1e9;
}

function bucketOf(age: number): 0 | 1 | 2 | 3 {
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  const ts = Date.now() / 1000 - age;
  if (ts >= startToday) return 0;
  if (ts >= startToday - 86400) return 1;
  if (ts >= startToday - 7 * 86400) return 2;
  return 3;
}

interface Chunk { root: SessionItem; items: SessionItem[]; age: number }

/** sessionItems 已按「父 → 子」平铺；把每个根和紧随其后的子会话打成一组，分组时整体移动 */
function chunksOf(items: SessionItem[]): Chunk[] {
  const out: Chunk[] = [];
  for (const it of items) {
    if (it.depth > 0 && out.length) {
      const c = out[out.length - 1];
      c.items.push(it);
      c.age = Math.min(c.age, ageSeconds(it));
    } else out.push({ root: it, items: [it], age: ageSeconds(it) });
  }
  return out;
}

/* ---------- 侧栏 ---------- */

export function Sidebar({ onCollapse }: { onCollapse: () => void }) {
  const lang = useLang();
  const sessions = useSessions();
  const hasWindow = useApp((st) => !!st.win);
  const askDelete = useCtl<boolean>("askDeleteSession") !== false;
  const [q, setQ] = useState("");
  const [renaming, setRenaming] = useState<number | null>(null);
  const [toDelete, setToDelete] = useState<SessionItem | null>(null);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const searchRef = useRef<HTMLInputElement>(null);
  const { width, startDrag } = useResizableWidth();
  const pluginsOn = useMainView((s) => s.view === "plugins");
  const backToChat = useMainView((s) => s.backToChat);

  const groups = useMemo(() => {
    const ql = q.trim().toLowerCase();
    if (ql) {
      return [{ key: "search", label: t(lang, "搜索结果", "Results"),
        items: sessions.filter((s) => (s.title || "").toLowerCase().includes(ql)).map((s) => ({ ...s, depth: 0 })) }];
    }
    const chunks = chunksOf(sessions);
    const pinned = chunks.filter((c) => c.root.pinned);
    const rest = chunks.filter((c) => !c.root.pinned);
    const labels = [t(lang, "今天", "Today"), t(lang, "昨天", "Yesterday"), t(lang, "7 天内", "Previous 7 days"), t(lang, "更早", "Older")];
    const buckets: Chunk[][] = [[], [], [], []];
    rest.forEach((c) => buckets[bucketOf(c.age)].push(c));
    const gs: { key: string; label: string; items: SessionItem[] }[] = [];
    if (pinned.length) gs.push({ key: "pinned", label: t(lang, "置顶", "Pinned"), items: pinned.flatMap((c) => c.items) });
    buckets.forEach((b, i) => {
      if (b.length) gs.push({ key: "b" + i, label: labels[i], items: b.sort((a, c) => a.age - c.age).flatMap((c) => c.items) });
    });
    return gs;
  }, [sessions, q, lang]);

  const doDelete = (it: SessionItem) => {
    if (askDelete) setToDelete(it);
    else act("deleteSession", it.idx);
  };
  const empty = groups.every((g) => g.items.length === 0);

  return (
    <aside className="sb" style={{ width }}>
      {/* 独立窗口模式下标题栏已有应用名与侧栏开关，这里不重复 */}
      {hasWindow ? <div className="sb-top-gap" /> : (
        <div className="sb-top">
          <span className="sb-brand"><BrandMark size={20} />Houdini Agent</span>
          <IconButton size="sm" icon={<PanelLeftClose />} label={t(lang, "收起侧栏", "Close sidebar")} shortcut="Ctrl+B"
            side="bottom" onClick={onCollapse} />
        </div>
      )}

      <div className="sb-actions">
        <Tooltip label={t(lang, "新对话", "New chat")} shortcut="Ctrl+Shift+O" side="right">
          <button className="sb-new" onClick={() => { backToChat(); act("newSession"); }}>
            <span className="sb-new-icon"><Plus /></span>
            <span>{t(lang, "新对话", "New chat")}</span>
          </button>
        </Tooltip>
        <label className="sb-search">
          <Search />
          <input ref={searchRef} value={q} placeholder={t(lang, "搜索对话…", "Search chats…")}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setQ("");
                searchRef.current?.blur();
              }
            }} />
          {q && (
            <button className="sb-search-clear" aria-label={t(lang, "清除", "Clear")} onClick={() => setQ("")}><X /></button>
          )}
        </label>
      </div>

      <nav className="sb-nav">
        <NavItem icon={<FolderKanban />} label={t(lang, "项目", "Projects")} onClick={() => openDialog("project")} />
        <NavItem icon={<Box />} label={t(lang, "Meshy 资产库", "Meshy library")} onClick={() => openPanel("library")} />
        <NavItem icon={<SlidersHorizontal />} label={t(lang, "场景面板", "Scene panels")} onClick={() => openPanel("panels")} />
        <NavItem icon={<Clock />} label={t(lang, "值班任务", "Watch tasks")} onClick={() => openPanel("watch")} />
        <NavItem icon={<Puzzle />} label={t(lang, "插件", "Plugins")} active={pluginsOn}
          onClick={() => (pluginsOn ? backToChat() : useMainView.getState().openPlugins())} />
        <CommunityNavItem lang={lang} />
      </nav>

      <div className="sb-list">
        {empty ? (
          <div className="sb-empty">{q ? t(lang, "没有匹配的对话", "No matching chats") : t(lang, "还没有对话", "No chats yet")}</div>
        ) : groups.map((g) => (
          <section key={g.key} className="sb-group">
            <button className="sb-group-label" onClick={() => setCollapsed((c) => ({ ...c, [g.key]: !c[g.key] }))}>
              <span>{g.label}</span>
              <ChevronDown className={cx("sb-group-chev", collapsed[g.key] && "is-collapsed")} />
            </button>
            {!collapsed[g.key] && g.items.map((it) => (
              <SessionRow key={it.id} it={it} lang={lang}
                canDelete={sessions.length > 1}
                renaming={renaming === it.idx}
                onRename={() => setRenaming(it.idx)}
                onRenameDone={(title) => {
                  setRenaming(null);
                  if (title != null && title.trim() && title.trim() !== it.title) act("renameSession", it.idx, title.trim());
                }}
                onDelete={() => doDelete(it)} />
            ))}
          </section>
        ))}
      </div>

      <UpdateCard />
      <AccountRow lang={lang} />

      <DeleteDialog lang={lang} item={toDelete} onClose={() => setToDelete(null)} />
      <div className="sb-resize" onMouseDown={startDrag} />
    </aside>
  );
}

function NavItem({ icon, label, onClick, active, badge }: { icon: ReactNode; label: string; onClick: () => void; active?: boolean; badge?: ReactNode }) {
  return (
    <button className={cx("sb-nav-item", active && "is-active")} aria-current={active ? "page" : undefined} onClick={onClick}>
      <span className="sb-nav-icon">{icon}</span>
      <span>{label}</span>
      {badge}
    </button>
  );
}

const UNREAD_POLL_MS = 3 * 60 * 1000;

/** 「社区」入口：登录时每 3 分钟查一次未读通知数（窗口在后台时不查），有未读显示数字 */
function CommunityNavItem({ lang }: { lang: Lang }) {
  const on = useMainView((s) => s.view === "community");
  const loggedIn = useCommunityAccount().loggedIn;
  const unread = useForumUnread((s) => s.unread);
  useEffect(() => {
    if (!loggedIn) {
      useForumUnread.getState().set(0);
      return;
    }
    refreshUnread();
    const h = window.setInterval(() => {
      if (document.visibilityState !== "hidden") refreshUnread();
    }, UNREAD_POLL_MS);
    return () => window.clearInterval(h);
  }, [loggedIn]);
  return (
    <NavItem icon={<Users />} label={t(lang, "社区", "Community")} active={on}
      badge={loggedIn && unread > 0 ? <span className="sb-nav-badge" aria-label={t(lang, `${unread} 条未读通知`, `${unread} unread notifications`)}>{unread > 99 ? "99+" : unread}</span> : null}
      onClick={() => (on ? useMainView.getState().backToChat() : useMainView.getState().openCommunity())} />
  );
}

/** 相对时间：悬停提示打开时才算，保证是"现在"的多久之前 */
function relTime(ts: number | undefined, lang: Lang): string {
  if (!ts) return "";
  const d = Math.max(0, Date.now() / 1000 - ts);
  const zh = lang === "zh";
  if (d < 60) return zh ? "刚刚" : "just now";
  if (d < 3600) return zh ? `${Math.floor(d / 60)} 分钟前` : `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return zh ? `${Math.floor(d / 3600)} 小时前` : `${Math.floor(d / 3600)}h ago`;
  const days = Math.floor(d / 86400);
  if (days < 7) return zh ? `${days} 天前` : `${days}d ago`;
  if (days < 30) return zh ? `${Math.floor(days / 7)} 周前` : `${Math.floor(days / 7)}w ago`;
  return new Date(ts * 1000).toLocaleDateString(zh ? "zh-CN" : "en-US", { year: "numeric", month: "short", day: "numeric" });
}

/** 会话行悬停提示：运行状态、多久之前；标题被截断时先给出完整标题 */
function SessionTip({ title, ts, lang, titleRef, status }: {
  title: string; ts?: number; lang: Lang; titleRef: React.RefObject<HTMLSpanElement | null>; status?: string;
}) {
  const el = titleRef.current;
  const cut = !!el && el.scrollWidth > el.clientWidth + 1;
  const when = relTime(ts, lang);
  return (
    <span className="sb-tip">
      {cut && <span className="sb-tip-title">{title}</span>}
      {status && <span className="sb-tip-time">{status}</span>}
      {when && <span className="sb-tip-time">{when}</span>}
    </span>
  );
}

function SessionRow({ it, lang, renaming, canDelete, onRename, onRenameDone, onDelete }: {
  it: SessionItem; lang: Lang; renaming: boolean; canDelete: boolean;
  onRename: () => void; onRenameDone: (title: string | null) => void; onDelete: () => void;
}) {
  const pluginsOn = useMainView((s) => s.view !== "chat");
  const [menuOpen, setMenuOpen] = useState(false);
  const moreRef = useRef<HTMLButtonElement>(null);
  const titleRef = useRef<HTMLSpanElement>(null);
  const title = it.title || t(lang, "新对话", "New chat");
  const items: MenuItem[] = [
    { key: "pin", label: it.pinned ? t(lang, "取消置顶", "Unpin") : t(lang, "置顶", "Pin"), icon: it.pinned ? <PinOff /> : <Pin />,
      onSelect: () => act("togglePinSession", it.idx) },
    { key: "rename", label: t(lang, "重命名", "Rename"), icon: <Pencil />, onSelect: onRename },
    { key: "fork", label: t(lang, "分叉会话", "Fork chat"), icon: <GitFork />, onSelect: () => act("forkSession", it.idx) },
    { key: "export", label: t(lang, "导出对话", "Export chat"), icon: <Download />,
      onSelect: async () => {
        if (!it.active) await act("switchSession", it.idx);
        act("menuAction", "export");
      } },
    { key: "sep", label: "", separator: true },
    { key: "del", label: t(lang, "删除", "Delete"), icon: <Trash2 />, danger: true, disabled: !canDelete, onSelect: onDelete },
  ];
  return (
    <Tooltip side="right" delay={500} disabled={renaming || menuOpen} label={<SessionTip title={title} ts={it.updated} lang={lang} titleRef={titleRef}
      status={it.running ? t(lang, "运行中", "Running") : it.unread && !it.active ? t(lang, "已完成", "Finished") : ""} />}>
    <div className={cx("sb-row", it.active && !pluginsOn && "is-active", menuOpen && "is-menu")}
      style={{ paddingLeft: 10 + it.depth * 16 }}
      onClick={() => {
        if (renaming) return;
        useMainView.getState().backToChat();
        if (!it.active) act("switchSession", it.idx);
      }}
      onDoubleClick={onRename}
      onContextMenu={(e) => {
        e.preventDefault();
        setMenuOpen(true);
      }}>
      {it.depth > 0 && <GitFork className="sb-row-fork" />}
      {renaming ? (
        <RenameInput initial={title} onDone={onRenameDone} />
      ) : (
        <span className="sb-row-title" ref={titleRef}>{title}</span>
      )}
      {it.running ? (
        <span className="sb-row-run" aria-label={t(lang, "运行中", "Running")}><Spinner size={11} /></span>
      ) : it.unread && !it.active ? (
        <span className="sb-row-done" aria-label={t(lang, "已完成，未查看", "Finished, unread")} />
      ) : null}
      {!renaming && (
        <button ref={moreRef} className="sb-row-more" aria-label={t(lang, "更多", "More")}
          onClick={(e) => {
            e.stopPropagation();
            setMenuOpen((o) => !o);
          }}>
          <MoreHorizontal />
        </button>
      )}
      <Popover open={menuOpen} onClose={() => setMenuOpen(false)} anchor={moreRef.current} placement="bottom-start">
        <div onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
          <Menu items={items} onClose={() => setMenuOpen(false)} />
        </div>
      </Popover>
    </div>
    </Tooltip>
  );
}

function RenameInput({ initial, onDone }: { initial: string; onDone: (v: string | null) => void }) {
  const [v, setV] = useState(initial);
  const ref = useRef<HTMLInputElement>(null);
  const done = useRef(false);
  useEffect(() => {
    ref.current?.focus();
    ref.current?.select();
  }, []);
  const finish = (val: string | null) => {
    if (done.current) return;
    done.current = true;
    onDone(val);
  };
  return (
    <input ref={ref} className="sb-rename" value={v} onChange={(e) => setV(e.target.value)}
      onClick={(e) => e.stopPropagation()}
      onBlur={() => finish(v)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === "Enter") finish(v);
        else if (e.key === "Escape") finish(null);
      }} />
  );
}

function DeleteDialog({ lang, item, onClose }: { lang: Lang; item: SessionItem | null; onClose: () => void }) {
  const [dontAsk, setDontAsk] = useState(false);
  useEffect(() => setDontAsk(false), [item]);
  return (
    <Dialog open={!!item} onClose={onClose} width={420} title={t(lang, "删除对话", "Delete chat")}
      footer={<>
        <Button variant="ghost" onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
        <Button variant="danger" autoFocus onClick={() => {
          if (!item) return;
          if (dontAsk) act("setAskDeleteSession", false);
          act("deleteSession", item.idx);
          onClose();
        }}>{t(lang, "删除", "Delete")}</Button>
      </>}>
      <p className="sb-del-text">
        {t(lang, "确定删除「", "Delete “")}<b>{item?.title}</b>{t(lang, "」吗？此操作无法撤销。", "”? This can’t be undone.")}
      </p>
      <label className="sb-del-check">
        <input type="checkbox" checked={dontAsk} onChange={(e) => setDontAsk(e.target.checked)} />
        {t(lang, "以后删除不再询问（可在 设置 › 会话 中恢复）", "Don’t ask again (re-enable in Settings › Sessions)")}
      </label>
    </Dialog>
  );
}

/* ---------- 底部账号行：社区账号的登录状态；点开是设置 / 帮助等菜单 ---------- */

function AccountRow({ lang }: { lang: Lang }) {
  const acct = useCommunityAccount();
  const providerLabel = useCtl<string>("providerLabel") || "";
  const provider = useCtl<string>("provider") || "";
  const version = useCtl<string>("appVersion") || "";
  const theme = useCtl<string>("appTheme") || "graphite";
  const hasWindow = useApp((s) => !!s.win);
  const [sub, setSub] = useState<{ email?: string; plan?: string } | null>(null);
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState<"main" | "help" | "dev">("main");
  const btnRef = useRef<HTMLButtonElement>(null);

  const loadSub = () => {
    query<any>("subscriptionStatus").then((st) => {
      // subscriptionStatus 在非订阅 provider 下会回落到 codex；只在标题与当前 provider 一致时展示
      if (st && st.kind && st.title && providerLabel.startsWith(st.title)) {
        const a = (st.accounts || [])[0];
        setSub(a ? { email: a.email, plan: a.plan } : { email: "" });
      } else setSub(null);
    }).catch(() => setSub(null));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadSub, [provider, providerLabel]);
  useSignal("subscriptionChanged", loadSub);

  const themes: [string, string][] = [
    ["day", t(lang, "日光", "Day")], ["graphite", t(lang, "石墨", "Graphite")],
    ["noir", t(lang, "墨黑", "Noir")], ["midnight", t(lang, "午夜", "Midnight")],
  ];
  const cu = acct.user || {};
  const community: MenuItem[] = acct.loggedIn ? [
    { key: "cm-acc", label: t(lang, "社区账号", "Community account"), icon: <UserRound />,
      onSelect: () => openDialog("settings", { page: "community" }) },
    { key: "cm-posts", label: t(lang, "账号页与我的作品", "Account page & my posts"), icon: <ExternalLink />,
      onSelect: () => act("communityOpenMyPosts") },
    { key: "cm-out", label: t(lang, "退出社区登录", "Sign out of the community"), icon: <LogOut />,
      onSelect: () => act("communityLogout") },
    { key: "sep0", label: "", separator: true },
  ] : [
    { key: "cm-in", label: t(lang, "登录 / 注册社区账号…", "Sign in / sign up…"), icon: <UserRound />,
      onSelect: () => openDialog("settings", { page: "community" }) },
    { key: "sep0", label: "", separator: true },
  ];
  const top: MenuItem[] = [
    ...community,
    { key: "settings", label: t(lang, "设置", "Settings"), icon: <Settings />, shortcut: "Ctrl+,", onSelect: () => openDialog("settings") },
    { key: "prov", label: t(lang, "模型与供应商", "Models & providers"), icon: <Blocks />, onSelect: () => openDialog("providers") },
    ...(sub ? [{ key: "subacc", label: t(lang, "订阅账号", "Subscription account"), icon: <UserRound />, onSelect: () => openDialog("subscription") }] : []),
    { key: "font", label: t(lang, "字体与字号", "Font & size"), icon: <Type />, onSelect: () => openDialog("font") },
    { key: "sep2", label: "", separator: true },
    { key: "skills", label: "Skills", icon: <Puzzle />, onSelect: () => openDialog("skills") },
    { key: "memory", label: t(lang, "长期记忆", "Memory"), icon: <Brain />, onSelect: () => openDialog("memory") },
  ];
  const bottom: MenuItem[] = [
    ...(hasWindow ? [{ key: "quick", label: t(lang, "快速输入窗口", "Quick entry window"), icon: <Zap />,
      onSelect: () => { callWindow("openQuickWindow").catch(() => {}); } }] : []),
    // 不关菜单，换成帮助 / 开发者页（Menu 先 onClose 再 onSelect，这里再打开）
    { key: "help", label: t(lang, "帮助", "Help"), icon: <CircleHelp />, submenu: true, onSelect: () => { setPage("help"); setOpen(true); } },
    { key: "dev", label: t(lang, "开发者", "Developer"), icon: <Code2 />, submenu: true, onSelect: () => { setPage("dev"); setOpen(true); } },
  ];
  const helpItems: MenuItem[] = [
    { key: "docs", label: t(lang, "使用说明", "Help"), icon: <BookOpen />, shortcut: "F1", onSelect: () => openHelp() },
    { key: "keys", label: t(lang, "键盘快捷键", "Keyboard shortcuts"), icon: <Keyboard />, shortcut: "Ctrl+/", onSelect: () => openDialog("shortcuts") },
    { key: "log", label: t(lang, "更新日志", "Release notes"), icon: <ScrollText />,
      onSelect: () => openDialog("release-notes") },
    { key: "h1", label: "", separator: true },
    { key: "trouble", label: t(lang, "故障排查", "Troubleshooting"), icon: <Wrench />, onSelect: () => openHelp("trouble/") },
    { key: "feedback", label: t(lang, "发送反馈…", "Send feedback…"), icon: <MessageSquareWarning />,
      onSelect: sendFeedback },
    { key: "site", label: t(lang, "官网", "Website"), icon: <Globe />, onSelect: () => act("openExternalUrl", HELP_URLS.site) },
    { key: "h2", label: "", separator: true },
    { key: "update", label: t(lang, "检查更新…", "Check for updates…"), icon: <RefreshCw />, onSelect: () => act("checkForUpdates") },
    { key: "about", label: t(lang, "关于 Houdini Agent", "About Houdini Agent") + (version ? `  v${version}` : ""), icon: <Info />,
      onSelect: () => openDialog("about") },
  ];
  const path = (kind: string) => () => act("openDevPath", kind);
  const devItems: MenuItem[] = [
    ...(hasWindow ? [{ key: "devtools", label: t(lang, "开发者工具（网页）", "Developer tools (web page)"), icon: <Code2 />,
      shortcut: "F12", onSelect: () => { callWindow("showDevTools").catch(() => {}); } }, { key: "s0", label: "", separator: true }] : []),
    { key: "logs", label: t(lang, "打开日志目录", "Open logs folder"), icon: <FolderOpen />, onSelect: path("data") },
    { key: "chat", label: "chat.log", icon: <FileText />, onSelect: path("chat_log") },
    { key: "launcher", label: "launcher.log", icon: <FileText />, onSelect: path("launcher_log") },
    { key: "bridge", label: t(lang, "Houdini 连接日志", "Houdini bridge log"), icon: <FileText />, onSelect: path("bridge_log") },
    { key: "tools", label: t(lang, "工具调用记录", "Tool call log"), icon: <FileText />, onSelect: path("tool_calls") },
    { key: "s1", label: "", separator: true },
    { key: "config", label: t(lang, "打开配置目录", "Open config folder"), icon: <FolderOpen />, onSelect: path("config") },
    { key: "reload", label: t(lang, "重新加载配置", "Reload configuration"), hint: t(lang, "Skill · MCP · 模型", "Skills · MCP · models"),
      icon: <RotateCw />, onSelect: () => act("reloadDevConfig") },
    { key: "s2", label: "", separator: true },
    { key: "diag", label: t(lang, "复制诊断信息", "Copy diagnostics"), icon: <ClipboardCopy />, onSelect: () => act("copyDiagnostics") },
    { key: "threads", label: t(lang, "导出线程现场", "Dump thread stacks"), icon: <Activity />, onSelect: () => act("dumpThreads") },
    { key: "freeze", label: t(lang, "卡顿记录", "Freeze reports"), hint: t(lang, "卡住几秒会自动记录", "recorded automatically"),
      icon: <FolderOpen />, onSelect: path("diagnostics") },
  ];
  const close = () => { setOpen(false); setPage("main"); };
  const sub2 = page === "help" ? { title: t(lang, "帮助", "Help"), items: helpItems }
    : page === "dev" ? { title: t(lang, "开发者", "Developer"), items: devItems } : null;

  return (
    <div className="sb-account">
      <button ref={btnRef} className={cx("sb-account-btn", open && "is-open")} onClick={() => setOpen((o) => !o)}>
        {acct.loggedIn
          ? <CommunityAvatar user={cu} className="sb-avatar" />
          : <span className="sb-avatar is-guest"><UserRound /></span>}
        <span className="sb-account-text">
          <span className="sb-account-name">{acct.loggedIn ? (cu.name || "?") : t(lang, "登录 / 注册", "Sign in / sign up")}</span>
          <span className="sb-account-sub">
            {acct.loggedIn
              ? (cu.email || (cu.github ? "GitHub · " + cu.github : t(lang, "社区账号", "Community account")))
              : t(lang, "社区账号 · 发布你的工具", "Community · share your tools")}
          </span>
        </span>
        <Settings className="sb-account-gear" />
      </button>
      <Popover open={open} onClose={close} anchor={btnRef.current} placement="top-start" className="sb-account-menu">
        {sub2 ? (<>
          <button className="ui-menu-item" onClick={() => setPage("main")}>
            <span className="ui-menu-icon"><ChevronLeft /></span>
            <span className="ui-menu-label">{sub2.title}</span>
          </button>
          <div className="ui-menu-sep" />
          <Menu items={sub2.items} onClose={close} />
        </>) : (<>
        {sub?.email && <div className="sb-acc-email">{t(lang, "模型订阅：", "Model subscription: ") + sub.email}</div>}
        <Menu items={top} onClose={close} />
        <div className="ui-menu-sep" />
        <div className="sb-seg-grid">
        <div className="sb-seg-row">
          <span className="sb-seg-label">{t(lang, "主题", "Theme")}</span>
          <div className="sb-seg">
            {themes.map(([v, l]) => (
              <button key={v} className={cx("sb-seg-btn", theme === v && "is-on")} onClick={() => act("setAppTheme", v)}>{l}</button>
            ))}
          </div>
        </div>
        <div className="sb-seg-row">
          <span className="sb-seg-label">{t(lang, "语言", "Language")}</span>
          <div className="sb-seg">
            <button className={cx("sb-seg-btn", lang === "zh" && "is-on")} onClick={() => act("menuAction", "lang_zh")}>中文</button>
            <button className={cx("sb-seg-btn", lang === "en" && "is-on")} onClick={() => act("menuAction", "lang_en")}>English</button>
          </div>
        </div>
        </div>
        <div className="ui-menu-sep" />
        <Menu items={bottom} onClose={close} />
        </>)}
      </Popover>
    </div>
  );
}

/* ---------- 宽度拖拽 ---------- */

function useResizableWidth() {
  const [width, setWidth] = useState<number>(() => {
    try {
      const v = Number(localStorage.getItem("hagent.sidebarWidth"));
      return v >= 220 && v <= 420 ? v : 272;
    } catch {
      return 272;
    }
  });
  const startDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = width;
    let last = w0;
    const move = (ev: MouseEvent) => {
      last = Math.max(220, Math.min(420, w0 + ev.clientX - x0));
      setWidth(last);
    };
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      document.body.classList.remove("is-col-resizing");
      try {
        localStorage.setItem("hagent.sidebarWidth", String(last));
      } catch { /* 私有模式等：忽略 */ }
    };
    document.body.classList.add("is-col-resizing");
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };
  return { width, startDrag };
}
