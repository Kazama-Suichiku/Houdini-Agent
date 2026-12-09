// 设置：记忆 / Skills / 软件
import { useEffect, useState } from "react";
import { Brain, ChevronDown, FilePen, FolderOpen, Search, Trash2, ExternalLink } from "lucide-react";
import { Button, IconButton, MenuButton, Switch, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Empty, Modal, Row, Tabs, TextInput } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";

/* ---------------- 记忆 ---------------- */

interface MemItem { id: string; title: string; body: string; meta: string }
interface MemStats { global?: number; project?: number; instructions?: number; has_project?: boolean }

export function MemoryPage() {
  const lang = useLang();
  const enabled = useCtl<boolean>("memoryEnabled");
  const [tab, setTab] = useState<"global" | "project" | "instructions">("global");
  const { data: stats } = useRpc<MemStats>("memoryStats", [], {}, { signals: ["managementChanged"] });
  const { data: items } = useRpc<MemItem[]>("memoryItems", [tab], [], { signals: ["managementChanged"] });
  const [editing, setEditing] = useState<string | null>(null);
  const editInstr = async (scope: string) => {
    const p = await rpc<string>("editInstructions", scope);
    if (p) setEditing(p);
  };
  return (
    <>
      <MemoryEditor path={editing} onClose={() => setEditing(null)} />
      <Row label={t(lang, "长期记忆", "Long-term memory")}
        desc={t(lang, "跨会话记住偏好与项目信息，保存在本机。", "Remembers preferences and project facts across sessions, stored locally.")}>
        <Switch checked={!!enabled} onChange={(v) => rpc("setMemoryEnabled", v)} label="memory" />
      </Row>
      <div className="st-mgr-bar">
        <Tabs value={tab} onChange={setTab} items={[
          { key: "global", label: t(lang, "全局", "Global"), count: stats.global || 0 },
          { key: "project", label: t(lang, "项目", "Project"), count: stats.project || 0 },
          { key: "instructions", label: t(lang, "说明文件", "Instruction files"), count: stats.instructions || 0 },
        ]} />
        <div className="st-mgr-actions">
          {tab !== "instructions" ? (
            <Button size="sm" variant="ghost" onClick={() => rpc("openMemoryFolder", tab)}><FolderOpen size={13} />{t(lang, "打开记忆目录", "Open folder")}</Button>
          ) : (
            <>
              <Button size="sm" variant="ghost" onClick={() => editInstr("user")}><FilePen size={13} />{t(lang, "编辑用户说明", "Edit user file")}</Button>
              <Button size="sm" variant="ghost" onClick={() => editInstr("project")}><FilePen size={13} />{t(lang, "编辑项目说明", "Edit project file")}</Button>
            </>
          )}
        </div>
      </div>
      {tab === "project" && stats.has_project === false && (
        <div className="kit-note st-gap">{t(lang, "当前没有已保存的 .hip，项目记忆需要先保存工程。", "No saved .hip yet — project memory needs a saved scene.")}</div>
      )}
      {tab === "instructions" && (
        <p className="st-hint st-gap">{t(lang, "HOUDINI_AGENT.md 会在每次对话时载入：用户级对所有工程生效，项目级只对当前工程生效。可用 @相对路径 导入其它 .md。",
          "HOUDINI_AGENT.md is loaded into every conversation: the user file applies everywhere, the project file only to this scene. Import other .md files with @relative/path.")}</p>
      )}
      {items.length === 0 ? (
        <Empty icon={<Brain />} title={tab === "instructions" ? t(lang, "还没有说明文件", "No instruction files") : t(lang, "还没有记忆", "No memories yet")}
          desc={tab === "instructions"
            ? t(lang, "点右上「编辑用户说明」创建一个。", "Use “Edit user file” to create one.")
            : t(lang, "对话中让助手「记住」某件事，或开启长期记忆后它会自动整理。", "Ask the assistant to remember something, or let it curate memories automatically.")} />
      ) : (
        <div className="kit-list">
          {items.map((m) => (
            <div key={m.id} className="kit-item">
              <div className="kit-item-main">
                <div className="kit-item-title"><span>{m.title}</span></div>
                {m.body && <div className="kit-item-desc">{m.body}</div>}
                <div className="kit-item-meta">{m.meta}</div>
              </div>
              <div className="kit-item-actions">
                <IconButton size="sm" icon={<FilePen />} label={t(lang, "查看 / 编辑", "View / edit")} onClick={() => setEditing(m.id)} />
                {tab !== "instructions" && (
                  <IconButton size="sm" icon={<Trash2 />} label={t(lang, "删除", "Delete")} onClick={() => rpc("deleteMemory", tab, m.id)} />
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

interface MemFile { ok: boolean; path?: string; name?: string; text?: string; error?: string }

/** 应用内查看 / 编辑记忆和说明文件（.md 不再交给系统去找外部程序）。 */
function MemoryEditor({ path, onClose }: { path: string | null; onClose: () => void }) {
  const lang = useLang();
  const [file, setFile] = useState<MemFile | null>(null);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!path) { setFile(null); return; }
    let live = true;
    rpc<MemFile>("readMemoryFile", path).then((f) => {
      if (!live) return;
      setFile(f || { ok: false, error: "?" });
      setText(f?.text || "");
    });
    return () => { live = false; };
  }, [path]);
  const dirty = !!file?.ok && text !== (file.text || "");
  const save = async () => {
    if (!path) return;
    setSaving(true);
    const ok = await rpc<boolean>("writeMemoryFile", path, text);
    setSaving(false);
    if (ok) setFile((f) => (f ? { ...f, text } : f));
  };
  const close = () => {
    if (dirty && !window.confirm(t(lang, "有未保存的修改，确定关闭？", "Discard unsaved changes?"))) return;
    onClose();
  };
  return (
    <Modal open={!!path} onClose={close} width={720} title={file?.name || t(lang, "记忆文件", "Memory file")}
      subtitle={<span className="kit-muted mem-ed-path">{path}</span>}
      footer={<>
        <Button size="sm" variant="ghost" onClick={() => path && rpc("openMemoryFile", path)}><ExternalLink size={13} />{t(lang, "在外部编辑器打开", "Open in external editor")}</Button>
        <span style={{ flex: 1 }} />
        <Button size="sm" variant="secondary" onClick={close}>{t(lang, "取消", "Cancel")}</Button>
        <Button size="sm" disabled={!dirty || saving} onClick={save}>{saving ? t(lang, "保存中…", "Saving…") : t(lang, "保存", "Save")}</Button>
      </>}>
      {file && !file.ok ? (
        <div className="kit-note">{t(lang, "无法打开：", "Can't open: ")}{file.error}</div>
      ) : (
        <textarea className="kit-textarea is-mono mem-ed-text" value={text} spellCheck={false}
          disabled={!file} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (dirty) save(); } }} />
      )}
    </Modal>
  );
}

/* ---------------- Skills ---------------- */

interface Skill { name: string; description: string; resources?: string[]; source?: string }

export function SkillsPage() {
  const lang = useLang();
  const [q, setQ] = useState("");
  const { data: skills, reload: rs } = useRpc<Skill[]>("skillItems", [], [], { signals: ["managementChanged"] });
  const { data: skillDir, reload: rd } = useRpc<string>("userSkillDir", [], "", { signals: ["managementChanged"] });
  const [dirDraft, setDirDraft] = useState<string | null>(null);
  const ql = q.trim().toLowerCase();
  const shown = skills.filter((s) => !ql || (s.name + " " + s.description).toLowerCase().includes(ql));

  return (
    <>
      <Row stack label={t(lang, "用户 Skill 目录", "User skill folder")}
        desc={t(lang, "额外加载这个目录里的 SKILL.md。", "Also loads SKILL.md files from this folder.")}>
        <TextInput mono value={dirDraft ?? skillDir} placeholder={t(lang, "未设置，仅使用内置 Skill", "Not set — built-in skills only")}
          onChange={(e) => setDirDraft(e.target.value)} />
        <Button size="sm" variant="secondary" onClick={async () => {
          const p = await rpc<string>("pickFolder", t(lang, "选择用户 Skill 目录", "Choose the user skill folder"));
          if (p) setDirDraft(p);
        }}>{t(lang, "浏览…", "Browse…")}</Button>
        <Button size="sm" variant="secondary" disabled={dirDraft === null || dirDraft === skillDir}
          onClick={() => rpc("setUserSkillDir", (dirDraft || "").trim()).then(() => {
            setDirDraft(null);
            rd();
            rs();
          })}>{t(lang, "应用", "Apply")}</Button>
      </Row>
      <div className="st-mgr-bar st-gap">
        <span className="kit-muted">{skills.length} Skills</span>
        <div className="st-mgr-actions">
          <div className="st-search"><Search size={13} /><input value={q} placeholder={t(lang, "筛选", "Filter")} onChange={(e) => setQ(e.target.value)} /></div>
        </div>
      </div>
      <div className="kit-list">
        {shown.map((s) => (
          <div key={s.name} className="kit-item">
            <div className="kit-item-main">
              <div className="kit-item-title">
                <span className="kit-mono">{s.name}</span>
                {s.source?.startsWith("plugin:") && <span className="kit-badge">{t(lang, "插件", "Plugin")} · {s.source.slice(7)}</span>}
              </div>
              {s.description && <div className="kit-item-desc">{s.description}</div>}
              {!!s.resources?.length && <div className="kit-item-meta">{s.resources.length} {t(lang, "个资源文件", "resources")}</div>}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

/* ---------------- 软件 ---------------- */

export interface AppItem {
  id: string; name: string; description: string; builtin: boolean; enabled: boolean;
  status: "connected" | "running" | "stopped"; detail: string[]; tools: number; skills: number;
}
interface OpenTarget { id: string; label: string; detail: string }

export function appStatusText(lang: "zh" | "en", a: AppItem) {
  if (!a.enabled) return t(lang, "已关闭", "Off");
  if (a.status === "connected") return t(lang, "已连接", "Connected");
  if (a.status === "running") return t(lang, "已打开，未连接", "Open, not connected");
  return t(lang, "未打开", "Not open");
}

/** 「打开」按钮：Houdini 弹版本选择；插件软件（UE）列最近工程。 */
export function OpenAppButton({ app, size = "sm", variant = "secondary" }: {
  app: AppItem; size?: "sm" | "md"; variant?: "primary" | "secondary" | "ghost";
}) {
  const lang = useLang();
  const [targets, setTargets] = useState<OpenTarget[]>([]);
  useEffect(() => {
    if (app.builtin || !app.enabled) return;
    rpc<OpenTarget[]>("appOpenTargets", app.id).then((r) => setTargets(Array.isArray(r) ? r : []));
  }, [app.id, app.builtin, app.enabled]);
  const label = t(lang, "打开 ", "Open ") + app.name;
  if (app.builtin || targets.length === 0) {
    return <Button size={size} variant={variant} disabled={!app.enabled} onClick={() => rpc("openApp", app.id, "")}>{label}</Button>;
  }
  return (
    <MenuButton placement="bottom-end"
      trigger={({ onClick, ref }) => (
        <span ref={ref}><Button size={size} variant={variant} onClick={onClick}>{label}<ChevronDown size={13} /></Button></span>
      )}
      items={[
        ...(targets.length > 1 ? [{ key: "h", header: true, label: t(lang, "最近的工程", "Recent projects") }] : []),
        ...targets.map((x) => ({ key: x.id || "_editor", label: x.label, hint: x.detail || undefined,
                                 onSelect: () => rpc("openApp", app.id, x.id) })),
      ]} />
  );
}

export function AppsPage() {
  const lang = useLang();
  const { data: items, reload } = useRpc<AppItem[]>("appItems", [], [],
    { signals: ["managementChanged", "appsChanged", "houdiniInstancesChanged", "appStatusChanged"] });
  return (
    <>
      <div className="st-apps-intro">
        {t(lang, "Agent 能操作的软件。关掉不用的软件，Agent 就不会再提它、也不会去连接它；没打开的软件，需要时 Agent 会先问你再打开。",
          "Apps the agent can work in. Turn off the ones you don't use and the agent won't mention or connect to them. When a task needs an app that isn't open, the agent asks before opening it.")}
      </div>
      {items.length === 0 ? <Empty title={t(lang, "没有可用的软件", "No apps")} /> : (
        <div className="kit-list">
          {items.map((a) => (
            <div key={a.id} className={cx("kit-item st-app", !a.enabled && "is-off")}>
              <div className="kit-item-main">
                <div className="kit-item-title">
                  <span>{a.name}</span>
                  <span className={cx("st-app-status", a.enabled && "is-" + a.status)}>{appStatusText(lang, a)}</span>
                </div>
                {a.description && <div className="kit-item-desc">{a.description}</div>}
                {a.enabled && a.detail.filter(Boolean).map((d, i) => <div key={i} className="kit-item-meta">{d}</div>)}
                <div className="kit-item-meta">
                  {t(lang, `${a.tools} 个工具 · ${a.skills} 个 Skill`, `${a.tools} tools · ${a.skills} skills`)}
                </div>
              </div>
              <div className="kit-item-actions">
                {a.enabled && a.status === "stopped" && <OpenAppButton app={a} />}
                <Switch checked={a.enabled} label={a.name}
                  onChange={(v) => rpc("setAppEnabled", a.id, v).then(reload)} />
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
