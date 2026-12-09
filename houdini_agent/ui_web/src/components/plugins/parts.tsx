// 插件目录的共用小部件：图标、卡片、已安装行、⋯ 菜单、文案。
import { createContext, useContext, useState, type ReactNode } from "react";
import {
  ArrowLeft, BadgeCheck, BookOpen, Box, Brush, Bug, Camera, Clock, Cloud, Code, Cpu, Database, Download, FileText, Film,
  FolderOpen, Frame, Gamepad2, GitBranch, Globe, Image, Layers, ListChecks, ListTree, MessageSquare, MoreHorizontal,
  Mountain, Network, NotebookText, Orbit, Package, Palette, Plug, Plus, Power, Puzzle, RefreshCw, Search, Shapes,
  Sparkles, Terminal, Trash2, Wand2, Workflow, Wrench,
} from "lucide-react";
import { emitLocal } from "../../bridge";
import { t, useLang } from "../../hooks";
import { IconButton, MenuButton, Tooltip, cx, type MenuItem } from "../ui";
import { rpc } from "../dialogs/rpc";
import type { PluginCard, PluginKind, Trust } from "./types";
import { VerifyBadge } from "./connect";

export type Lang = "zh" | "en";

export const PLUGIN_SIGNALS = ["pluginsChanged", "managementChanged", "appStatusChanged", "appsChanged"];

/* ---------------- 文案 ---------------- */

export function kindLabel(lang: Lang, k: PluginKind) {
  switch (k) {
    case "app": return t(lang, "软件", "App");
    case "skills": return "Skills";
    case "mcp": return t(lang, "连接器", "Connector");
    case "hooks": return t(lang, "钩子", "Hooks");
    default: return k;
  }
}

export function trustLabel(lang: Lang, tr: Trust) {
  if (tr === "official") return t(lang, "官方", "Official");
  if (tr === "catalog") return t(lang, "目录收录", "In catalog");
  return t(lang, "未收录", "Not listed");
}

export function trustHint(lang: Lang, tr: Trust) {
  if (tr === "official") return t(lang, "由 Houdini Agent 官方提供。", "Made by Houdini Agent.");
  if (tr === "catalog") return t(lang, "已收录在 Houdini Agent 插件目录，安装前仍会列出它要运行的命令。",
    "Listed in the Houdini Agent catalog. You still review the commands it runs before installing.");
  return t(lang, "来自本地文件夹或未收录的 GitHub 仓库，没有经过目录审核。只安装你信任的来源。",
    "From a local folder or an unlisted GitHub repo, not reviewed for the catalog. Only install sources you trust.");
}

/** 「软件 + Skills · 由 X 提供」 */
export function metaLine(lang: Lang, p: Pick<PluginCard, "kinds" | "publisher">) {
  const kinds = p.kinds.map((k) => kindLabel(lang, k)).join(" + ");
  const by = p.publisher ? t(lang, `由 ${p.publisher} 提供`, `By ${p.publisher}`) : "";
  return [kinds, by].filter(Boolean).join(" · ");
}

/** 来源的简短显示：owner/repo、本地路径、内置 */
export function sourceText(lang: Lang, source: string, repository = "") {
  if (source.startsWith("github:")) return source.slice(7);
  if (source.startsWith("local:")) return source.slice(6);
  if (source === "builtin") return t(lang, "随 Houdini Agent 附带", "Bundled with Houdini Agent");
  if (repository) return repository.replace(/^https?:\/\/(www\.)?github\.com\//, "").replace(/^https?:\/\//, "");
  return t(lang, "插件目录", "Catalog");
}

export function fmtSize(n: number) {
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
  if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
  return n + " B";
}

/* ---------------- 图标 ---------------- */

const HUES = [18, 38, 145, 175, 205, 230, 265, 300, 340];

/** 清单里 "icon": "lucide:<名字>" 可用的图标（只打包这些；其它名字退回首字母图标） */
const GLYPHS: Record<string, typeof Plus> = {
  BookOpen, Box, Brush, Bug, Camera, Clock, Cloud, Code, Cpu, Database, Download, FileText, Film, FolderOpen, Frame,
  Gamepad2, GitBranch, Globe, Image, Layers, ListChecks, ListTree, MessageSquare, Mountain, Network, NotebookText, Orbit,
  Package, Palette, Plug, Puzzle, Search, Shapes, Sparkles, Terminal, Wand2, Workflow, Wrench,
};

/** 图标统一放在同尺寸的圆角方块里：官方 logo / 缓存的远程图标（后端给本机 file:/// 地址，方图铺满）、
 *  lucide 线条图标，或者首字母。图片坏了退回首字母。 */
export function PluginIcon({ icon, name, size = 40 }: { icon: string; name: string; size?: number }) {
  const [broken, setBroken] = useState("");
  const style = { width: size, height: size, borderRadius: Math.round(size * 0.26) };
  if (icon.startsWith("lucide:")) {
    const Ico = GLYPHS[icon.slice(7)];
    if (Ico) {
      return <span className="pg-icon is-glyph" style={style}><Ico size={Math.round(size * 0.5)} strokeWidth={1.7} /></span>;
    }
  } else if ((icon.startsWith("file:") || icon.startsWith("data:image/")) && broken !== icon) {
    return (
      <span className="pg-icon is-img" style={style}>
        <img src={icon} alt="" draggable={false} onError={() => setBroken(icon)} />
      </span>
    );
  }
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const letter = (name.trim()[0] || "?").toUpperCase();
  return (
    <span className="pg-icon is-letter" style={{ ...style, fontSize: Math.round(size * 0.44), background: `hsl(${HUES[h % HUES.length]} 38% 46%)` }}>
      {letter}
    </span>
  );
}

export function TrustCheck({ trust }: { trust: Trust }) {
  const lang = useLang();
  if (trust === "local") return null;
  return (
    <Tooltip label={trustLabel(lang, trust)}>
      <span className={cx("pg-check", `is-${trust}`)}><BadgeCheck /></span>
    </Tooltip>
  );
}

/* ---------------- 共享动作 ---------------- */

interface Ctx { askUninstall: (p: PluginCard) => void }
export const PluginCtx = createContext<Ctx>({ askUninstall: () => {} });

/** 开始暂存（安装 / 更新）：通知审核弹窗进入「正在获取…」，再调后端 */
let stageSeq = 0;
export function stage(method: "stagePlugin" | "updatePlugin", arg: string, label: string) {
  const rid = `${Date.now().toString(36)}-${++stageSeq}`;
  emitLocal("ui:plugin-staging", { label, rid });
  rpc(method, arg, rid).catch((e) => emitLocal("ui:plugin-staging-failed", { rid, error: String(e?.message || e) }));
}

export function usePluginMenu() {
  const lang = useLang();
  const { askUninstall } = useContext(PluginCtx);
  return (p: PluginCard): MenuItem[] => [
    ...(p.required ? [] : [{ key: "toggle", icon: <Power />, label: p.enabled ? t(lang, "停用", "Disable") : t(lang, "启用", "Enable"),
      onSelect: () => rpc("setPluginEnabled", p.id, !p.enabled) }]),
    ...(p.builtin ? [] : [{ key: "update", icon: <RefreshCw />,
      label: p.update_available ? t(lang, "更新", "Update") : t(lang, "检查更新", "Check for updates"),
      onSelect: () => stage("updatePlugin", p.id, p.name) }]),
    { key: "folder", icon: <FolderOpen />, label: t(lang, "打开文件夹", "Open folder"), onSelect: () => rpc("openPluginFolder", p.id) },
    ...(p.builtin ? [] : [
      { key: "sep", label: "", separator: true },
      { key: "remove", icon: <Trash2 />, label: t(lang, "卸载", "Uninstall"), danger: true, onSelect: () => askUninstall(p) },
    ]),
  ];
}

export function MoreMenu({ p, size = "sm" }: { p: PluginCard; size?: "sm" | "md" }) {
  const lang = useLang();
  const menu = usePluginMenu();
  return (
    <MenuButton placement="bottom-end" items={() => menu(p)}
      trigger={({ onClick, ref, open }) => (
        <span ref={ref} onClick={(e) => e.stopPropagation()}>
          <IconButton size={size} icon={<MoreHorizontal />} label={t(lang, "更多", "More")} active={open} onClick={onClick} />
        </span>
      )} />
  );
}

/* ---------------- 卡片 / 行 ---------------- */

function StateTag({ p }: { p: PluginCard }) {
  const lang = useLang();
  if (!p.installed) return null;
  if (p.needs_setup) return <span className="pg-tag is-warn">{t(lang, "待配置", "Needs setup")}</span>;
  if (p.update_available) return <span className="pg-tag is-accent">{t(lang, "有更新", "Update")}</span>;
  return <span className="pg-tag">{p.enabled ? t(lang, "已安装", "Installed") : t(lang, "已停用", "Disabled")}</span>;
}

export function PluginCardView({ p, onOpen }: { p: PluginCard; onOpen: (id: string) => void }) {
  const lang = useLang();
  return (
    <div className={cx("pg-card", p.installed && !p.enabled && "is-off")} role="button" tabIndex={0}
      onClick={() => onOpen(p.id)} onKeyDown={(e) => e.key === "Enter" && onOpen(p.id)}>
      <PluginIcon icon={p.icon} name={p.name} />
      <div className="pg-card-main">
        <div className="pg-card-name"><span>{p.name}</span><TrustCheck trust={p.trust} /></div>
        <div className="pg-card-desc">{p.description}</div>
        <div className="pg-card-meta"><VerifyBadge v={p.verify} /><span>{metaLine(lang, p)}</span></div>
      </div>
      <div className="pg-card-side">
        {p.installed ? <StateTag p={p} /> : (
          <span className="pg-card-add" onClick={(e) => e.stopPropagation()}>
            <IconButton size="sm" icon={<Plus />} label={t(lang, "添加", "Add")}
              onClick={() => stage("stagePlugin", "catalog:" + p.id, p.name)} />
          </span>
        )}
      </div>
    </div>
  );
}

export function PluginRow({ p, onOpen }: { p: PluginCard; onOpen: (id: string) => void }) {
  const lang = useLang();
  return (
    <div className={cx("pg-row", !p.enabled && "is-off")} role="button" tabIndex={0}
      onClick={() => onOpen(p.id)} onKeyDown={(e) => e.key === "Enter" && onOpen(p.id)}>
      <PluginIcon icon={p.icon} name={p.name} size={34} />
      <div className="pg-row-main">
        <div className="pg-card-name">
          <span>{p.name}</span><TrustCheck trust={p.trust} />
          <VerifyBadge v={p.verify} compact />
          {!p.enabled && <span className="pg-tag">{t(lang, "已停用", "Disabled")}</span>}
          {p.needs_setup && <span className="pg-tag is-warn">{t(lang, "待配置", "Needs setup")}</span>}
          {p.update_available && <span className="pg-tag is-accent">{t(lang, "有更新", "Update")}</span>}
        </div>
        <div className="pg-card-desc">{p.description}</div>
      </div>
      <span className="pg-row-meta">{metaLine(lang, p)}</span>
      <MoreMenu p={p} />
    </div>
  );
}

export function CardGrid({ items, onOpen }: { items: PluginCard[]; onOpen: (id: string) => void }) {
  return <div className="pg-grid">{items.map((p) => <PluginCardView key={p.id} p={p} onOpen={onOpen} />)}</div>;
}

export function RowList({ items, onOpen }: { items: PluginCard[]; onOpen: (id: string) => void }) {
  return <div className="pg-rows">{items.map((p) => <PluginRow key={p.id} p={p} onOpen={onOpen} />)}</div>;
}

export function SectionHead({ title, more, onMore }: { title: ReactNode; more?: ReactNode; onMore?: () => void }) {
  return (
    <div className="pg-sec-head">
      <h2 className="pg-sec-title">{title}</h2>
      {onMore && <button className="pg-more" onClick={onMore}>{more}</button>}
    </div>
  );
}

export function BackLink({ onClick }: { onClick: () => void }) {
  const lang = useLang();
  return <button className="pg-back" onClick={onClick}><ArrowLeft />{t(lang, "插件", "Plugins")}</button>;
}
