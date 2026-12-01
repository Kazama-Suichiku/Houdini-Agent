// 设置：记忆 / 规则 / 插件与工具（对应 QML ManagementContent 的三种 mode）
import { useEffect, useMemo, useState } from "react";
import { Brain, FilePen, FolderOpen, Plus, RotateCcw, ScrollText, Search, Settings2, Trash2, ExternalLink } from "lucide-react";
import { Button, IconButton, Switch, cx, pushToast } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Field, Modal, Row, Section, Tabs, TextArea, TextInput } from "../dialogs/kit";
import { rpc, rpcSafe, useRpc } from "../dialogs/rpc";

/* ---------------- 记忆 ---------------- */

interface MemItem { id: string; title: string; body: string; meta: string }
interface MemStats { global?: number; project?: number; instructions?: number; has_project?: boolean }

export function MemoryPage() {
  const lang = useLang();
  const enabled = useCtl<boolean>("memoryEnabled");
  const [tab, setTab] = useState<"global" | "project" | "instructions">("global");
  const { data: stats } = useRpc<MemStats>("memoryStats", [], {}, { signals: ["managementChanged"] });
  const { data: items } = useRpc<MemItem[]>("memoryItems", [tab], [], { signals: ["managementChanged"] });
  return (
    <>
      <Row label={t(lang, "长期记忆", "Long-term memory")}
        desc={t(lang, "让助手跨会话记住你的偏好与项目信息。记忆以 Markdown 文件保存在本机。", "Let the assistant remember preferences and project facts across sessions. Stored as Markdown files on this computer.")}>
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
              <Button size="sm" variant="ghost" onClick={() => rpc("editInstructions", "user")}><FilePen size={13} />{t(lang, "编辑用户说明", "Edit user file")}</Button>
              <Button size="sm" variant="ghost" onClick={() => rpc("editInstructions", "project")}><FilePen size={13} />{t(lang, "编辑项目说明", "Edit project file")}</Button>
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
                <IconButton size="sm" icon={<ExternalLink />} label={t(lang, "打开", "Open")} onClick={() => rpc("openMemoryFile", m.id)} />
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

/* ---------------- 规则 ---------------- */

interface Rule { id: string; title: string; content: string; enabled: boolean; source: string; readonly: boolean; path: string }

export function RulesPage() {
  const lang = useLang();
  const { data: rules, reload } = useRpc<Rule[]>("rulesItems", [], [], { signals: ["managementChanged"] });
  const [selId, setSelId] = useState<string>("");
  const [draft, setDraft] = useState({ title: "", content: "", enabled: true });
  const [dirty, setDirty] = useState(false);
  const sel = rules.find((r) => r.id === selId) || rules[0];
  useEffect(() => {
    if (!sel || dirty) return;
    setDraft({ title: sel.title, content: sel.content, enabled: sel.enabled !== false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel?.id, sel?.title, sel?.content, sel?.enabled]);
  const pick = (r: Rule) => {
    if (dirty && r.id !== sel?.id) {
      pushToast(t(lang, "当前规则有未保存修改，请先保存或取消", "This rule has unsaved changes — save or discard first"));
      return;
    }
    setSelId(r.id);
  };
  const add = async () => {
    const r = await rpcSafe<{ id?: string }>({}, "addRule");
    setDirty(false);
    if (r.id) setSelId(r.id);
    reload();
  };
  const save = async () => {
    if (!sel) return;
    const ok = await rpcSafe<boolean>(false, "saveRule", sel.id, draft.title, draft.content, draft.enabled);
    if (ok) {
      setDirty(false);
      reload();
    }
  };
  const edit = (p: Partial<typeof draft>) => {
    setDraft((d) => ({ ...d, ...p }));
    setDirty(true);
  };
  return (
    <div className="st-rules">
      <div className="st-rules-list">
        <div className="st-rules-head">
          <span>{t(lang, "规则", "Rules")} · {rules.length}</span>
          <IconButton size="sm" icon={<Plus />} label={t(lang, "新建规则", "New rule")} onClick={add} />
        </div>
        <div className="st-rules-items">
          {rules.map((r) => (
            <button key={r.id || r.title} className={cx("st-rule", sel?.id === r.id && "is-on")} onClick={() => pick(r)}>
              <span className="st-rule-title">{r.title || t(lang, "未命名", "Untitled")}</span>
              <span className="st-rule-meta">
                <span className={cx("st-dot", r.enabled !== false && !r.readonly && "is-ok")} />
                {r.readonly ? t(lang, "文件 · 只读", "File · read-only") : r.enabled === false ? t(lang, "已停用", "Off") : t(lang, "已启用", "On")}
              </span>
            </button>
          ))}
        </div>
        <button className="kit-link st-rules-folder" onClick={() => rpc("openRulesFolder")}><FolderOpen />{t(lang, "打开规则目录", "Open rules folder")}</button>
      </div>
      <div className="st-rules-edit">
        {!sel ? (
          <Empty icon={<ScrollText />} title={t(lang, "还没有规则", "No rules yet")}
            desc={t(lang, "规则会注入到每次对话、长期生效。", "Rules are injected into every conversation.")}>
            <Button variant="primary" onClick={add}><Plus size={14} />{t(lang, "新建规则", "New rule")}</Button>
          </Empty>
        ) : (
          <>
            <div className="st-rules-row">
              <Field label={t(lang, "标题", "Title")}>
                <TextInput value={draft.title} disabled={sel.readonly} onChange={(e) => edit({ title: e.target.value })} />
              </Field>
              <div className="st-rules-toggle">
                <span className="kit-field-label">{t(lang, "启用", "Enabled")}</span>
                <Switch checked={draft.enabled} disabled={sel.readonly} onChange={(v) => edit({ enabled: v })} label="enabled" />
              </div>
            </div>
            <TextArea className="st-rules-body" value={draft.content} readOnly={sel.readonly}
              placeholder={t(lang, "写下这条规则的内容…", "Write the rule…")} onChange={(e) => edit({ content: e.target.value })} />
            <div className="st-rules-foot">
              <span className="st-hint is-inline st-ellipsis">
                {sel.readonly ? (sel.path || t(lang, "文件规则 · 只读", "File rule · read-only"))
                  : dirty ? t(lang, "有未保存修改", "Unsaved changes") : t(lang, "界面规则", "UI rule")}
              </span>
              {!sel.readonly && (
                <>
                  <Button variant="ghost" size="sm" className="st-danger-text" onClick={() => rpc("deleteRule", sel.id)}><Trash2 size={13} />{t(lang, "删除", "Delete")}</Button>
                  {dirty && <Button variant="ghost" size="sm" onClick={() => {
                    setDirty(false);
                    setDraft({ title: sel.title, content: sel.content, enabled: sel.enabled !== false });
                  }}>{t(lang, "放弃", "Discard")}</Button>}
                  <Button variant="primary" size="sm" disabled={!dirty} onClick={save}>{t(lang, "保存", "Save")}</Button>
                </>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/* ---------------- 插件与工具 ---------------- */

interface Plugin { name: string; version: string; author: string; description: string; enabled: boolean; settings: boolean }
interface Tool { name: string; source: string; plugin_name?: string; tags?: string[]; modes?: string[]; enabled: boolean; description: string }
interface Skill { name: string; description: string; resources?: string[] }
interface PSetting { key: string; label: string; type: string; value: any; default?: any; options?: any[] }

export function PluginsPage() {
  const lang = useLang();
  const [tab, setTab] = useState<"plugins" | "tools" | "skills">("plugins");
  const [q, setQ] = useState("");
  const { data: plugins, reload: rp } = useRpc<Plugin[]>("pluginItems", [], [], { signals: ["managementChanged"] });
  const { data: tools, reload: rt } = useRpc<Tool[]>("toolItems", [], [], { signals: ["managementChanged"] });
  const { data: skills, reload: rs } = useRpc<Skill[]>("skillItems", [], [], { signals: ["managementChanged"] });
  const { data: skillDir, reload: rd } = useRpc<string>("userSkillDir", [], "", { signals: ["managementChanged"] });
  const [dirDraft, setDirDraft] = useState<string | null>(null);
  const [settingsOf, setSettingsOf] = useState<string | null>(null);
  const ql = q.trim().toLowerCase();
  const match = (s: string) => !ql || s.toLowerCase().includes(ql);
  const toolGroups = useMemo(() => {
    const g: Record<string, Tool[]> = {};
    tools.filter((x) => match(x.name + " " + x.description)).forEach((x) => (g[x.source || "tool"] ||= []).push(x));
    return g;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tools, ql]);

  return (
    <>
      <div className="st-mgr-bar">
        <Tabs value={tab} onChange={setTab} items={[
          { key: "plugins", label: t(lang, "插件", "Plugins"), count: plugins.length },
          { key: "tools", label: t(lang, "工具", "Tools"), count: tools.length },
          { key: "skills", label: "Skills", count: skills.length },
        ]} />
        <div className="st-mgr-actions">
          <div className="st-search"><Search size={13} /><input value={q} placeholder={t(lang, "筛选", "Filter")} onChange={(e) => setQ(e.target.value)} /></div>
          {tab === "plugins" && (
            <>
              <IconButton size="sm" icon={<RotateCcw />} label={t(lang, "重载全部插件", "Reload all plugins")} onClick={() => rpc("reloadAllPlugins").then(() => {
                rp();
                rt();
              })} />
              <IconButton size="sm" icon={<FolderOpen />} label={t(lang, "打开插件目录", "Open plugins folder")} onClick={() => rpc("openPluginsFolder")} />
            </>
          )}
        </div>
      </div>

      {tab === "plugins" && (
        plugins.filter((p) => match(p.name + " " + p.description)).length === 0 ? (
          <Empty title={t(lang, "没有插件", "No plugins")} desc={t(lang, "把插件放进插件目录后点「重载」。", "Drop plugins into the plugins folder, then reload.")} />
        ) : (
          <div className="kit-list">
            {plugins.filter((p) => match(p.name + " " + p.description)).map((p) => (
              <div key={p.name} className="kit-item">
                <div className="kit-item-main">
                  <div className="kit-item-title"><span>{p.name}</span>{p.version && <Badge>{p.version}</Badge>}</div>
                  {p.description && <div className="kit-item-desc">{p.description}</div>}
                  {p.author && <div className="kit-item-meta">{p.author}</div>}
                </div>
                <div className="kit-item-actions">
                  {p.settings && <IconButton size="sm" icon={<Settings2 />} label={t(lang, "插件设置", "Plugin settings")} onClick={() => setSettingsOf(p.name)} />}
                  <IconButton size="sm" icon={<RotateCcw />} label={t(lang, "重载", "Reload")} onClick={() => rpc("reloadPlugin", p.name).then(rp)} />
                  <Switch checked={p.enabled !== false} label={p.name} onChange={(v) => rpc("setPluginEnabled", p.name, v).then(() => {
                    rp();
                    rt();
                  })} />
                </div>
              </div>
            ))}
          </div>
        )
      )}

      {tab === "tools" && (
        <>
          <p className="st-hint st-gap">{t(lang, "关闭的工具不会提供给模型。设置保存在本机配置中。", "Disabled tools are not offered to the model. Saved in the local config.")}</p>
          {Object.entries(toolGroups).map(([src, list]) => (
            <Section key={src} title={<span className="st-group-title">{src}<span className="kit-muted"> · {list.length}</span></span>}>
              <div className="kit-list">
                {list.map((x) => (
                  <div key={x.name} className="kit-item is-dense">
                    <div className="kit-item-main">
                      <div className="kit-item-title"><span className="kit-mono">{x.name}</span>
                        {x.plugin_name && <Badge>{x.plugin_name}</Badge>}</div>
                      {x.description && <div className="kit-item-desc">{x.description}</div>}
                    </div>
                    <Switch checked={x.enabled !== false} label={x.name} onChange={(v) => rpc("setToolEnabled", x.name, v).then(rt)} />
                  </div>
                ))}
              </div>
            </Section>
          ))}
        </>
      )}

      {tab === "skills" && (
        <>
          <Row stack label={t(lang, "用户 Skill 目录", "User skill folder")}
            desc={t(lang, "除内置 Skill 外，再从这个目录加载你自己的 SKILL.md。", "Load your own SKILL.md files from this folder in addition to the built-in skills.")}>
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
          <div className="kit-list st-gap">
            {skills.filter((s) => match(s.name + " " + s.description)).map((s) => (
              <div key={s.name} className="kit-item">
                <div className="kit-item-main">
                  <div className="kit-item-title"><span className="kit-mono">{s.name}</span></div>
                  {s.description && <div className="kit-item-desc">{s.description}</div>}
                  {!!s.resources?.length && <div className="kit-item-meta">{s.resources.length} {t(lang, "个资源文件", "resources")}</div>}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
      <PluginSettingsDialog name={settingsOf} onClose={() => setSettingsOf(null)} />
    </>
  );
}

function PluginSettingsDialog({ name, onClose }: { name: string | null; onClose: () => void }) {
  const lang = useLang();
  const [rows, setRows] = useState<PSetting[] | null>(null);
  useEffect(() => {
    setRows(null);
    if (name) rpcSafe<PSetting[]>([], "pluginSettings", name).then(setRows);
  }, [name]);
  if (!name) return null;
  const set = (i: number, v: any) => setRows((rs) => (rs ? rs.map((r, j) => (j === i ? { ...r, value: v } : r)) : rs));
  return (
    <Modal open onClose={onClose} width={480} title={`${t(lang, "插件设置", "Plugin settings")} · ${name}`}
      footer={(
        <>
          <Button variant="ghost" onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant="primary" disabled={!rows?.length} onClick={() => {
            rpc("savePluginSettings", name, JSON.stringify(rows || [])).catch(() => {});
            onClose();
          }}>{t(lang, "保存", "Save")}</Button>
        </>
      )}>
      {rows && rows.length === 0 && <div className="kit-muted">{t(lang, "这个插件没有可配置项。", "This plugin has no settings.")}</div>}
      <div className="dlg-form">
        {(rows || []).map((r, i) => r.type === "bool" ? (
          <Row key={r.key} label={r.label || r.key}><Switch checked={!!r.value} onChange={(v) => set(i, v)} label={r.key} /></Row>
        ) : r.options && r.options.length ? (
          <Field key={r.key} label={r.label || r.key}>
            <select className="kit-input" value={String(r.value ?? "")} onChange={(e) => set(i, e.target.value)}>
              {r.options.map((o: any) => <option key={String(o)} value={String(o)}>{String(o)}</option>)}
            </select>
          </Field>
        ) : (
          <Field key={r.key} label={r.label || r.key}>
            <TextInput value={r.value === undefined || r.value === null ? "" : String(r.value)} onChange={(e) => set(i, e.target.value)} />
          </Field>
        ))}
      </div>
    </Modal>
  );
}
