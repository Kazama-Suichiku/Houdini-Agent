// 设置：记忆 / Skills / 插件
import { useState } from "react";
import { Brain, FilePen, FolderOpen, Search, Trash2, ExternalLink } from "lucide-react";
import { Button, IconButton, Switch } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Empty, Row, Tabs, TextInput } from "../dialogs/kit";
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

/* ---------------- 插件 ---------------- */

interface PluginItem { id: string; name: string; description: string; version?: string; enabled: boolean; tools: string[]; skills: string[] }

export function PluginsPage() {
  const lang = useLang();
  const { data: items, reload } = useRpc<PluginItem[]>("pluginItems", [], [], { signals: ["managementChanged"] });
  return (
    <>
      <div className="st-intro">
        {t(lang,
          "插件把 Houdini 之外的软件接进 Agent。插件的工具平时不发给模型，只在工具索引里各占一行，模型用到时才加载完整定义；插件的 Skill 不进系统提示词。停用后工具、Skill 和索引都不再出现，当前对话从下一条消息起生效。",
          "Plugins connect software other than Houdini. Their tools are not sent to the model up front: each takes one line in the tool index and its full definition loads only when the model needs it. Plugin skills stay out of the system prompt. A disabled plugin's tools, skills and index lines disappear; the current conversation picks it up from the next message.")}
      </div>
      {items.length === 0 ? <Empty title={t(lang, "没有插件", "No plugins")} /> : (
        <div className="kit-list">
          {items.map((p) => (
            <div key={p.id} className="kit-item">
              <div className="kit-item-main">
                <div className="kit-item-title">
                  <span>{p.name}</span>
                  {p.version && <span className="kit-badge">v{p.version}</span>}
                </div>
                {p.description && <div className="kit-item-desc st-desc-full">{p.description}</div>}
                <div className="kit-item-meta">
                  {p.tools.length} {t(lang, "个工具", "tools")} · {p.skills.length} Skills{p.skills.length ? " (" + p.skills.join(", ") + ")" : ""}
                </div>
              </div>
              <div className="kit-item-actions">
                <Switch checked={p.enabled} label={p.id}
                  onChange={(v) => rpc("setPluginEnabled", p.id, v).then(reload)} />
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
