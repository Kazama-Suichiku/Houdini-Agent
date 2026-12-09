// 插件详情页：头部（图标 / 标题 / 来源 · 简介 / 添加或开关 + ⋯）、概览 / 文件标签页、右侧信息栏、相关插件。
import { useEffect, useState } from "react";
import {
  ChevronRight, ExternalLink, FileText, Info, Plus, ShieldAlert, ShieldCheck, Globe, Terminal,
} from "lucide-react";
import { t, useLang } from "../../hooks";
import { Button, IconButton, Spinner, Switch, Tooltip, cx } from "../ui";
import { Empty, Modal, Tabs } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";
import { Markdown } from "../markdown/Markdown";
import { appStatusText, OpenAppButton, type AppItem } from "../settings/PagesManage";
import {
  BackLink, CardGrid, MoreMenu, PLUGIN_SIGNALS, PluginIcon, SectionHead, TrustCheck, fmtSize, sourceText, stage, trustHint, trustLabel, type Lang,
} from "./parts";
import { ServersBlock, SetupBlock, VerifyBadge, verifyHint, verifyLabel } from "./connect";
import type { PluginCard, PluginDetail, PluginFileText, PluginHook, PluginSkill } from "./types";

const HOOK_TEXT: Record<string, [string, string]> = {
  SessionStart: ["在会话开始时运行命令", "Runs a command when a session starts"],
  PreToolUse: ["在工具调用前运行命令", "Runs a command before a tool call"],
  PostToolUse: ["在工具调用后运行命令", "Runs a command after a tool call"],
  UserPromptSubmit: ["在你发送消息时运行命令", "Runs a command when you send a message"],
  Stop: ["在 Agent 结束本轮时运行命令", "Runs a command when the agent finishes its turn"],
};

export function hookText(lang: Lang, h: PluginHook) {
  const x = HOOK_TEXT[h.event];
  return x ? t(lang, x[0], x[1]) : t(lang, `在 ${h.event} 时运行命令`, `Runs a command on ${h.event}`);
}

const BINARY = /\.(png|jpe?g|gif|webp|ico|bmp|tiff?|exr|hdr|zip|7z|gz|tar|exe|dll|pyd|so|dylib|bin|hda|hdanc|otl|bgeo(\.sc)?|ttf|otf|woff2?|pdf|uasset|umap|fbx|abc|usdc)$/i;

const stripFrontmatter = (s: string) => s.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, "");

export function PluginDetailView({ id, catalog, onBack, onOpen }: {
  id: string; catalog: PluginCard[]; onBack: () => void; onOpen: (id: string) => void;
}) {
  const lang = useLang();
  const { data: d, loading } = useRpc<PluginDetail | null>("pluginDetail", [id], null, { signals: PLUGIN_SIGNALS });
  const [tab, setTab] = useState<"overview" | "files">("overview");

  if (!d) {
    return (
      <>
        <BackLink onClick={onBack} />
        {loading ? <div className="pg-loading"><Spinner size={18} /></div> :
          <Empty title={t(lang, "找不到这个插件", "Plugin not found")} desc={t(lang, "它可能已被卸载或从目录移除。", "It may have been uninstalled or removed from the catalog.")} />}
      </>
    );
  }
  const related = d.related.map((r) => catalog.find((p) => p.id === r)).filter(Boolean) as PluginCard[];

  return (
    <>
      <BackLink onClick={onBack} />
      <header className="pd-head">
        <PluginIcon icon={d.icon} name={d.name} size={56} />
        <div className="pd-head-main">
          <h1 className="pd-title"><span>{d.name}</span><TrustCheck trust={d.trust} /><VerifyBadge v={d.verify} /></h1>
          <div className="pd-sub">
            <span className={cx("pd-src", d.source !== "builtin" && "is-mono")}>{sourceText(lang, d.source, d.repository)}</span>
            {d.description && <> · {d.description}</>}
          </div>
        </div>
        <div className="pd-head-actions">
          {d.repository && (
            <IconButton icon={<ExternalLink />} label={t(lang, "在浏览器打开", "Open in browser")} onClick={() => rpc("openExternalUrl", d.repository)} />
          )}
          {d.installed ? (
            <>
              {d.required ? <span className="pg-tag">{t(lang, "必需", "Required")}</span> : (
                <Tooltip label={d.enabled ? t(lang, "已启用", "Enabled") : t(lang, "已停用", "Disabled")}>
                  <span className="pd-switch"><Switch checked={d.enabled} label={d.name} onChange={(v) => rpc("setPluginEnabled", d.id, v)} /></span>
                </Tooltip>
              )}
              <MoreMenu p={d} size="md" />
            </>
          ) : (
            <Button variant="primary" onClick={() => stage("stagePlugin", "catalog:" + d.id, d.name)}><Plus size={14} />{t(lang, "添加", "Add")}</Button>
          )}
        </div>
      </header>

      {d.kinds.includes("app") && d.installed && <AppStatus id={d.id} />}

      <div className="pd-body">
        <div className="pd-main">
          <Tabs value={tab} onChange={setTab} className="pd-tabs" items={[
            { key: "overview", label: t(lang, "概览", "Overview") },
            { key: "files", label: t(lang, "文件", "Files"), count: d.installed ? d.files.length : undefined },
          ]} />
          {tab === "overview" ? <Overview d={d} /> : <Files d={d} />}
        </div>
        <Aside d={d} />
      </div>

      {related.length > 0 && (
        <section className="pg-sec pd-related">
          <SectionHead title={t(lang, "相关插件", "Related plugins")} />
          <CardGrid items={related.slice(0, 4)} onOpen={onOpen} />
        </section>
      )}
    </>
  );
}

/* ---------------- 软件连接状态 ---------------- */

function AppStatus({ id }: { id: string }) {
  const lang = useLang();
  const { data: apps } = useRpc<AppItem[]>("appItems", [], [], { signals: PLUGIN_SIGNALS.concat("houdiniInstancesChanged") });
  const a = apps.find((x) => x.id === id);
  if (!a) return null;
  return (
    <div className="pd-app">
      <span className={cx("st-app-status", a.enabled && "is-" + a.status)}>{appStatusText(lang, a)}</span>
      {a.enabled && a.detail.filter(Boolean).map((x, i) => <span key={i} className="pd-app-detail">{x}</span>)}
      <span className="pd-app-detail">{t(lang, `${a.tools} 个工具 · ${a.skills} 个 Skill`, `${a.tools} tools · ${a.skills} skills`)}</span>
      <span className="pg-toolbar-gap" />
      {a.enabled && a.status !== "connected" && <OpenAppButton app={a} />}
    </div>
  );
}

/* ---------------- 概览 ---------------- */

function Overview({ d }: { d: PluginDetail }) {
  const lang = useLang();
  return (
    <div className="pd-overview">
      {d.installed && d.inputs.length > 0 && <SetupBlock d={d} />}
      {d.installed && d.mcp.length > 0 && <ServersBlock d={d} />}
      <Markdown text={d.overview || d.description} className="pd-md" />
      {!d.installed && d.inputs.length > 0 && (
        <div className="kit-note pd-gap">
          {t(lang, "安装时需要填写：", "You'll be asked for: ")}{d.inputs.map((i) => i.label + (i.required ? "" : t(lang, "（可选）", " (optional)"))).join(t(lang, "、", ", "))}
        </div>
      )}

      {d.skills.length > 0 && (
        <section className="pd-block">
          <h3 className="pd-block-title">Skills <span className="pd-count">{d.skills.length}</span></h3>
          <div className="pd-list">
            {d.skills.map((s) => <SkillRow key={s.name} d={d} s={s} />)}
          </div>
        </section>
      )}

      {d.mcp.length > 0 && (
        <section className="pd-block">
          <h3 className="pd-block-title">{t(lang, "连接器（MCP）", "Connectors (MCP)")}</h3>
          <div className="pd-list">
            {d.mcp.map((m) => (
              <div key={m.name} className="pd-item">
                <div className="pd-item-head">
                  <span className="pd-item-name">{m.name}</span>
                  <span className="pg-tag">{m.transport === "http" ? "HTTP" : m.transport === "sse" ? "SSE" : "stdio"}</span>
                  {m.oauth && <span className="pg-tag">{t(lang, "OAuth 登录", "OAuth sign-in")}</span>}
                </div>
                <code className="pd-cmd">{m.command}</code>
              </div>
            ))}
          </div>
        </section>
      )}

      {d.hooks.length > 0 && (
        <section className="pd-block">
          <h3 className="pd-block-title">{t(lang, "钩子", "Hooks")}</h3>
          <div className="pd-list">
            {d.hooks.map((h, i) => (
              <div key={i} className="pd-item">
                <div className="pd-item-head">
                  <span className="pd-item-name">{hookText(lang, h)}</span>
                  {h.matcher && <span className="pg-tag is-mono">{h.matcher}</span>}
                </div>
                <code className="pd-cmd">{h.command}</code>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function SkillRow({ d, s }: { d: PluginDetail; s: PluginSkill }) {
  const lang = useLang();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<PluginFileText | null>(null);
  const [showFile, setShowFile] = useState(false);
  const canRead = d.installed && !!s.path;
  const toggleFile = () => {
    if (!showFile && !file) {
      rpc<PluginFileText>("readPluginFile", d.id, s.path)
        .then((f) => setFile(f || { ok: false, text: "", error: "?" }))
        .catch((e) => setFile({ ok: false, text: "", error: String(e?.message || e) }));
    }
    setShowFile((v) => !v);
  };
  return (
    <div className={cx("pd-skill", open && "is-open")}>
      <button className="pd-skill-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className="pd-skill-text">
          <span className="pd-item-name is-mono">{s.name}</span>
          <span className="pd-skill-desc">{s.description}</span>
        </span>
        <ChevronRight className="pd-chev" />
      </button>
      {open && (
        <div className="pd-skill-body">
          {s.description && <p className="pd-skill-full">{s.description}</p>}
          {canRead ? (
            <button className="kit-link" onClick={toggleFile}><FileText />{showFile ? t(lang, "收起 SKILL.md", "Hide SKILL.md") : "SKILL.md"}</button>
          ) : s.url ? (
            <button className="kit-link" onClick={() => rpc("openExternalUrl", s.url)}><FileText />SKILL.md<ExternalLink /></button>
          ) : (
            <span className="kit-muted pd-small">{t(lang, "安装后可查看 SKILL.md", "Install to view SKILL.md")}</span>
          )}
          {showFile && (
            <div className="pd-file-inline">
              {!file ? <Spinner /> : file.ok ? <Markdown variant="compact" text={stripFrontmatter(file.text)} /> :
                <span className="kit-muted">{t(lang, "无法读取：", "Can't read: ")}{file.error}</span>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------------- 文件 ---------------- */

function Files({ d }: { d: PluginDetail }) {
  const lang = useLang();
  const [path, setPath] = useState<string | null>(null);
  if (!d.installed) {
    return <div className="kit-note pd-gap">{t(lang, "安装后可查看文件。", "Install the plugin to browse its files.")}
      {d.repository && <> <button className="kit-link" onClick={() => rpc("openExternalUrl", d.repository)}>{t(lang, "在 GitHub 上查看", "View on GitHub")}<ExternalLink /></button></>}
    </div>;
  }
  if (!d.files.length) return <Empty title={t(lang, "没有文件", "No files")} />;
  return (
    <>
      <div className="pd-list pd-gap">
        {d.files.map((f) => {
          const text = !BINARY.test(f.path) && f.size < 2 * 1024 * 1024;
          return (
            <button key={f.path} className="pd-file" disabled={!text} onClick={() => setPath(f.path)}>
              <FileText />
              <span className="pd-file-path">{f.path}</span>
              <span className="pd-file-size">{fmtSize(f.size)}</span>
            </button>
          );
        })}
      </div>
      <FileModal id={d.id} path={path} onClose={() => setPath(null)} />
    </>
  );
}

function FileModal({ id, path, onClose }: { id: string; path: string | null; onClose: () => void }) {
  const lang = useLang();
  const [f, setF] = useState<PluginFileText | null>(null);
  useEffect(() => {
    setF(null);
    if (!path) return;
    let live = true;
    rpc<PluginFileText>("readPluginFile", id, path)
      .then((r) => live && setF(r || { ok: false, text: "", error: "?" }))
      .catch((e) => live && setF({ ok: false, text: "", error: String(e?.message || e) }));
    return () => { live = false; };
  }, [id, path]);
  const md = !!path && /\.md$/i.test(path);
  return (
    <Modal open={!!path} onClose={onClose} width={760} title={path?.split("/").pop()} subtitle={<span className="kit-mono">{path}</span>}
      closeLabel={t(lang, "关闭", "Close")}>
      <div className="pd-file-view">
        {!f ? <Spinner /> : !f.ok ? <div className="kit-note">{t(lang, "无法读取：", "Can't read: ")}{f.error}</div> :
          md ? <Markdown variant="compact" text={stripFrontmatter(f.text)} /> : <pre className="pd-pre">{f.text}</pre>}
      </div>
    </Modal>
  );
}

/* ---------------- 右侧信息栏 ---------------- */

function Aside({ d }: { d: PluginDetail }) {
  const lang = useLang();
  const link = (url: string, text: string) => (
    <button className="pd-link" onClick={() => rpc("openExternalUrl", url)}>{text}<ExternalLink /></button>
  );
  return (
    <aside className="pd-aside">
      <div className="pd-meta">
        <div className="pd-meta-label">{t(lang, "开发者", "Developer")}</div>
        <div className="pd-meta-val">{d.publisher || "—"}</div>
        <div className="pd-trust">
          <span className={cx("pd-trust-badge", `is-${d.trust}`)}>{trustLabel(lang, d.trust)}</span>
          <Tooltip label={trustHint(lang, d.trust)}><span className="pd-info"><Info /></span></Tooltip>
        </div>
      </div>
      {d.verify.status !== "builtin" && d.verify.status !== "na" && (
        <div className="pd-meta">
          <div className="pd-meta-label">{t(lang, "连接测试", "Connection test")}</div>
          <div className="pd-meta-val">{verifyLabel(lang, d.verify)}</div>
          <div className="kit-muted pd-small">{verifyHint(lang, d.verify)}</div>
        </div>
      )}
      <div className="pd-meta">
        <div className="pd-meta-label">{t(lang, "安全与访问权限", "Safety & access")}</div>
        {d.runs_commands && <div className="pd-perm is-warn"><Terminal />{t(lang, "会在你的电脑上运行命令", "Runs commands on your computer")}</div>}
        {d.network && <div className="pd-perm"><Globe />{t(lang, "会访问网络", "Accesses the network")}</div>}
        {d.kinds.includes("app") && d.tools > 0 && (
          <div className="pd-perm"><ShieldAlert />{t(lang, `提供 ${d.tools} 个工具，可操作对应软件`, `Adds ${d.tools} tools that control the app`)}</div>
        )}
        {!d.runs_commands && !d.network && !(d.kinds.includes("app") && d.tools > 0) && (
          <div className="pd-perm is-ok"><ShieldCheck />{t(lang, "只包含文本 Skill，不运行代码", "Text skills only, runs no code")}</div>
        )}
      </div>
      {d.repository && (
        <div className="pd-meta">
          <div className="pd-meta-label">{t(lang, "源代码", "Source code")}</div>
          {link(d.repository, d.repository.replace(/^https?:\/\/(www\.)?/, ""))}
        </div>
      )}
      {d.categories.length > 0 && (
        <div className="pd-meta">
          <div className="pd-meta-label">{t(lang, "类别", "Categories")}</div>
          <div className="st-chips pd-chips">{d.categories.map((c) => <span key={c} className="st-chip">{c}</span>)}</div>
        </div>
      )}
      <dl className="pd-facts">
        {d.version && <><dt>{t(lang, "版本", "Version")}</dt><dd>{d.version}</dd></>}
        {d.license && <><dt>{t(lang, "许可证", "License")}</dt><dd>{d.license}</dd></>}
        {d.added && <><dt>{t(lang, "上架时间", "Listed")}</dt><dd>{d.added}</dd></>}
        {d.author && <><dt>{t(lang, "作者", "Author")}</dt><dd>{d.author_url ? link(d.author_url, d.author) : d.author}</dd></>}
        {d.homepage && d.homepage !== d.repository && <><dt>{t(lang, "主页", "Homepage")}</dt><dd>{link(d.homepage, d.homepage.replace(/^https?:\/\/(www\.)?/, ""))}</dd></>}
      </dl>
    </aside>
  );
}
