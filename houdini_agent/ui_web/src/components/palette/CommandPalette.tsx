// 命令面板（Ctrl+K）：后端 commandPaletteItems(query) 的动作 / 会话 / 模型 / 节点 + 前端本地条目
// （设置页、主题、语言、对话框入口），模糊匹配后统一排序；runPaletteItem 执行后端条目。
// 同时承载全局快捷键（Ctrl+K / Ctrl+N / Ctrl+Shift+O / Ctrl+, / Ctrl+/ / F1 / F12）与 paletteUiAction 信号。
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Box, Command, Cpu, CornerDownLeft, FileCode2, GitFork, LayoutTemplate, MessageSquare,
  Moon, Search, Settings, Workflow, Zap,
} from "lucide-react";
import { callWindow, emitLocal } from "../../bridge";
import { useApp, useCtl } from "../../store";
import { t, useLang, useSignal } from "../../hooks";
import { cx } from "../ui";
import { act, openDialog, openHelp, openPanel, query, useLocalEvent } from "../sidebar/rpc";
import { useMainView } from "../plugins/view";
import "./palette.css";

interface PItem { kind: string; val: string; title: string; sub?: string; tag?: string; run?: () => void; local?: boolean }

/** 子序列模糊匹配：连续命中 / 词首命中加分；不匹配返回 -1 */
export function fuzzyScore(hay: string, q: string): number {
  const h = hay.toLowerCase();
  const n = q.toLowerCase().replace(/\s+/g, "");
  if (!n) return 0;
  const sub = h.indexOf(n);
  if (sub >= 0) return 1000 - sub * 2 - (h.length - n.length) * 0.1 + (sub === 0 ? 200 : 0);
  let score = 0;
  let hi = 0;
  let streak = 0;
  for (const ch of n) {
    const at = h.indexOf(ch, hi);
    if (at < 0) return -1;
    streak = at === hi ? streak + 1 : 0;
    const wordStart = at === 0 || /[\s/_\-.(·]/.test(h[at - 1]);
    score += 10 + streak * 6 + (wordStart ? 8 : 0) - Math.min(at - hi, 10);
    hi = at + 1;
  }
  return score;
}

const TAG_ICON: Record<string, ReactNode> = {
  Action: <Zap />, Panel: <Workflow />, Theme: <Moon />, Window: <Command />, Custom: <FileCode2 />, Config: <Settings />,
  Houdini: <Box />, Session: <MessageSquare />, Model: <Cpu />, Node: <GitFork />, Settings: <Settings />, Dialog: <LayoutTemplate />,
};

function useLocalItems(lang: "zh" | "en"): PItem[] {
  const theme = useCtl<string>("appTheme") || "graphite";
  return useMemo(() => {
    const L = (zh: string, en: string) => t(lang, zh, en);
    const settings = (page: string, zh: string, en: string): PItem => ({
      kind: "local", val: "settings:" + page, title: L("设置 › ", "Settings › ") + L(zh, en), tag: "Settings",
      run: () => openDialog("settings", { page }), local: true,
    });
    const themes: [string, string, string][] = [["day", "日光", "Day"], ["graphite", "石墨", "Graphite"], ["noir", "墨黑", "Noir"], ["midnight", "午夜", "Midnight"]];
    return [
      settings("general", "常规", "General"),
      settings("providers", "模型与供应商", "Models & providers"),
      settings("appearance", "外观", "Appearance"),
      settings("sessions", "会话", "Sessions"),
      settings("subscription", "订阅", "Subscriptions"),
      settings("images", "图片生成", "Image generation"),
      settings("memory", "记忆", "Memory"),
      settings("skills", "Skills", "Skills"),
      settings("updates", "更新", "Updates"),
      { kind: "local", val: "plugins", title: L("打开插件", "Open plugins"), sub: L("软件、连接器、Skills", "Apps, connectors, skills"), tag: "Panel",
        run: () => useMainView.getState().openPlugins(), local: true },
      { kind: "local", val: "projects", title: L("项目工作区…", "Project workspaces…"), tag: "Dialog", run: () => openDialog("project"), local: true },
      { kind: "local", val: "providers", title: L("管理供应商…", "Manage providers…"), tag: "Dialog", run: () => openDialog("providers"), local: true },
      { kind: "local", val: "houdini", title: L("连接 / 启动 Houdini…", "Connect / launch Houdini…"), tag: "Houdini", run: () => openDialog("houdini-picker"), local: true },
      { kind: "local", val: "font", title: L("字体与字号…", "Font & size…"), tag: "Theme", run: () => openDialog("font"), local: true },
      { kind: "local", val: "about", title: L("关于 Houdini Agent", "About Houdini Agent"), tag: "Dialog", run: () => openDialog("about"), local: true },
      { kind: "local", val: "update", title: L("检查更新", "Check for updates"), tag: "Action", run: () => act("menuAction", "update"), local: true },
      ...themes.filter(([v]) => v !== theme).map(([v, zh, en]) => ({
        kind: "local", val: "theme:" + v, title: L("主题：", "Theme: ") + L(zh, en), tag: "Theme",
        run: () => act("setAppTheme", v), local: true,
      })),
      { kind: "local", val: "lang", title: lang === "zh" ? "Switch to English" : "切换到简体中文", tag: "Settings",
        run: () => act("menuAction", lang === "zh" ? "lang_en" : "lang_zh"), local: true },
    ];
  }, [lang, theme]);
}

export function CommandPalette() {
  const lang = useLang();
  const langRef = useRef(lang);
  langRef.current = lang;
  const hasWindow = useApp((s) => !!s.win);
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [remote, setRemote] = useState<PItem[]>([]);
  const [base, setBase] = useState<PItem[]>([]);
  const [sel, setSel] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const local = useLocalItems(lang);

  // 全局快捷键
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "F12") {   // 网页开发者工具（只有独立窗口有）
        e.preventDefault();
        callWindow("showDevTools").catch(() => {});
        return;
      }
      if (e.key === "F1") {
        e.preventDefault();
        openHelp();
        return;
      }
      const mod = e.ctrlKey || e.metaKey;
      if (!mod || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "k" && !e.shiftKey) {
        e.preventDefault();
        setOpen((o) => !o);
      } else if ((k === "n" && !e.shiftKey) || (k === "o" && e.shiftKey)) {
        e.preventDefault();
        useMainView.getState().backToChat();
        act("newSession");
      } else if (k === "," && !e.shiftKey) {
        e.preventDefault();
        openDialog("settings");
      } else if (k === "/" && !e.shiftKey) {
        e.preventDefault();
        openDialog("shortcuts");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useLocalEvent("ui:open-palette", () => setOpen(true));

  // 后端条目里由前端处理的动作
  useSignal("paletteUiAction", (a: string) => {
    // open_panels / open_watch 由 SidePanel 自己订阅处理
    if (a === "toggle_find") emitLocal("ui:toggle-find", {});
    else if (a === "toggle_pin" && hasWindow) callWindow("togglePinOnTop").catch(() => {});
    else if (a === "toggle_mini" && hasWindow) callWindow("toggleMiniMode").catch(() => {});
  });

  useEffect(() => {
    if (!open) return;
    setQ("");
    setSel(0);
    requestAnimationFrame(() => inputRef.current?.focus());
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const h = window.setTimeout(() => {
      query<PItem[]>("commandPaletteItems", q).then((r) => {
        if (!alive) return;
        const list = Array.isArray(r) ? r : [];
        setRemote(list);
        if (!q) setBase(list);
      }).catch(() => {});
    }, q ? 90 : 0);
    return () => {
      alive = false;
      window.clearTimeout(h);
    };
  }, [q, open, lang]);

  const items = useMemo(() => {
    const qs = q.trim();
    // 后端按子串过滤；再把空查询时的全量条目一起做本地模糊匹配（拼写不连续也能命中）
    const seen = new Set<string>();
    const all = [...remote, ...(qs ? base : []), ...local].filter((it) => {
      const k = it.kind + ":" + it.val;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    if (!qs) {
      // 空查询：后端条目（动作 → 会话 → 模型）在前，本地设置条目收在最后
      return all.slice(0, 40);
    }
    return all
      .map((it) => {
        const s = Math.max(fuzzyScore(it.title, qs), fuzzyScore(`${it.title} ${it.sub || ""} ${it.tag || ""}`, qs) - 50);
        return { it, s };
      })
      .filter((x) => x.s >= 0)
      .sort((a, b) => b.s - a.s)
      .slice(0, 40)
      .map((x) => x.it);
  }, [remote, base, local, q]);

  useEffect(() => setSel(0), [q]);
  useEffect(() => {
    (listRef.current?.querySelector(".is-sel") as HTMLElement | null)?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const run = (it: PItem | undefined) => {
    if (!it) return;
    setOpen(false);
    if (it.run) it.run();
    else if (it.kind === "action" && it.val === "settings") openDialog("settings");
    else if (it.kind === "action" && it.val === "tokens") openDialog("token");
    else if (it.kind === "action" && it.val === "open_library") openPanel("library");
    else if (it.kind === "action" && it.val === "skills") openDialog("skills");
    else if (it.kind === "action" && it.val === "memory_mgr") openDialog("memory");
    else act("runPaletteItem", it.kind, it.val);
  };

  if (!open) return null;

  // 分组标题：按 tag 连续段显示
  let lastTag = "";
  return (
    <div className="pal-scrim" onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}>
      <div className="pal" role="dialog" aria-label={t(lang, "命令面板", "Command palette")}>
        <label className="pal-search">
          <Search />
          <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)}
            placeholder={t(lang, "搜索命令、会话、模型或 Houdini 节点路径…", "Search commands, chats, models or node paths…")}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setSel((s) => Math.min(items.length - 1, s + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setSel((s) => Math.max(0, s - 1));
              } else if (e.key === "Enter") {
                e.preventDefault();
                run(items[sel]);
              } else if (e.key === "Escape") {
                e.preventDefault();
                setOpen(false);
              }
            }} />
          <kbd className="ui-kbd">Esc</kbd>
        </label>
        <div ref={listRef} className="pal-list">
          {items.length === 0 && <div className="pal-empty">{t(lang, "没有匹配项", "No results")}</div>}
          {items.map((it, i) => {
            const tag = it.tag || "";
            const head = !q.trim() && tag !== lastTag ? tag : "";
            lastTag = tag;
            return (
              <div key={it.kind + ":" + it.val + ":" + i}>
                {head && <div className="pal-group">{groupLabel(lang, head)}</div>}
                <button className={cx("pal-item", i === sel && "is-sel")} onMouseMove={() => i !== sel && setSel(i)}
                  onClick={() => run(it)}>
                  <span className="pal-icon">{TAG_ICON[tag] || (it.kind === "local" ? <Settings /> : <Zap />)}</span>
                  <span className="pal-text">
                    <span className="pal-title">{it.title}</span>
                    {it.sub && <span className="pal-sub">{it.sub}</span>}
                  </span>
                  {q.trim() && tag && <span className="pal-tag">{groupLabel(lang, tag)}</span>}
                  {i === sel && <CornerDownLeft className="pal-enter" />}
                </button>
              </div>
            );
          })}
        </div>
        <div className="pal-foot">
          <span><kbd className="ui-kbd">↑</kbd><kbd className="ui-kbd">↓</kbd> {t(lang, "选择", "Navigate")}</span>
          <span><kbd className="ui-kbd">Enter</kbd> {t(lang, "执行", "Run")}</span>
          <span className="pal-foot-r"><kbd className="ui-kbd">Ctrl K</kbd></span>
        </div>
      </div>
    </div>
  );
}

function groupLabel(lang: "zh" | "en", tag: string) {
  const zh: Record<string, string> = {
    Action: "操作", Panel: "面板", Theme: "外观", Window: "窗口", Custom: "自定义", Config: "配置", Houdini: "Houdini",
    Session: "会话", Model: "模型", Node: "节点", Settings: "设置", Dialog: "打开",
  };
  return lang === "zh" ? zh[tag] || tag : tag;
}
