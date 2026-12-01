// 设置：常规 / 外观 / 会话 / 更新 / 关于
import { useEffect, useState } from "react";
import { Check, FolderKanban, LayoutTemplate, Timer } from "lucide-react";
import { Button, Switch, Spinner, cx } from "../ui";
import { useCtl } from "../../store";
import { useSignal, t, useLang } from "../../hooks";
import { Badge, Progress, Row, Section, Segmented } from "../dialogs/kit";
import { FontScaleControl } from "../dialogs/SimpleDialogs";
import { openDialog, openPanel, readPrefs, rpc, rpcSafe, writePrefs } from "../dialogs/rpc";

const set = (slot: string, ...a: unknown[]) => rpc(slot, ...a).catch(() => {});

/* ---------------- 常规 ---------------- */

export function GeneralPage() {
  const lang = useLang();
  const showThinking = useCtl<boolean>("showThinking");
  const cook = useCtl<boolean>("cookRealtime");
  const confirm = useCtl<boolean>("confirmMode");
  const memory = useCtl<boolean>("memoryEnabled");
  const [prefs, setPrefs] = useState(readPrefs);
  return (
    <>
      <Section title={t(lang, "语言", "Language")}>
        <Row label={t(lang, "界面语言", "Interface language")} desc={t(lang, "切换后界面与助手回复语言随之改变。", "Changes the UI and the assistant's reply language.")}>
          <Segmented value={lang} onChange={(k) => set("menuAction", k === "zh" ? "lang_zh" : "lang_en")}
            options={[{ key: "zh", label: "中文" }, { key: "en", label: "English" }]} />
        </Row>
      </Section>
      <Section title={t(lang, "行为", "Behavior")}>
        <Row label={t(lang, "每步操作需批准", "Ask before each action")}
          desc={t(lang, "执行会修改场景或产生费用的工具前，逐个弹出确认卡。", "Show a confirmation card before tools that modify the scene or cost credits.")}>
          <Switch checked={!!confirm} onChange={(v) => set("setConfirmMode", v)} label="confirm" />
        </Row>
        <Row label={t(lang, "显示思考过程", "Show thinking")}
          desc={t(lang, "在回答里显示模型的思考过程。", "Show the model's reasoning inside replies.")}>
          <Switch checked={!!showThinking} onChange={(v) => set("setThink", v)} label="thinking" />
        </Row>
        <Row label={t(lang, "实时 Cook", "Realtime cook")}
          desc={t(lang, "修改场景的工具执行后立即重算。关闭可在批量操作时提速。", "Recook right after scene-changing tools. Turn off to speed up batch edits.")}>
          <Switch checked={!!cook} onChange={(v) => set("setCookRealtime", v)} label="cook" />
        </Row>
        <Row label={t(lang, "长期记忆", "Long-term memory")}
          desc={t(lang, "跨会话记住你的偏好与项目信息。可在「记忆」中查看与删除。", "Remember your preferences and project facts across sessions. Manage them under Memory.")}>
          <Switch checked={!!memory} onChange={(v) => set("setMemoryEnabled", v)} label="memory" />
        </Row>
      </Section>
      <Section title={t(lang, "对话显示", "Conversation")}>
        <Row label={t(lang, "自动滚动到最新", "Auto-scroll to latest")}
          desc={t(lang, "生成回复时自动跟随到底部；向上滚动时暂停跟随。", "Follow the reply as it streams; scrolling up pauses following.")}>
          <Switch checked={prefs.autoScroll} onChange={(v) => setPrefs(writePrefs({ autoScroll: v }))} label="autoscroll" />
        </Row>
      </Section>
    </>
  );
}

/* ---------------- 外观 ---------------- */

export function AppearancePage() {
  const lang = useLang();
  const theme = useCtl<string>("appTheme") || "graphite";
  const accent = useCtl<string>("accentKey") || "warm";
  const font = useCtl<string>("fontFamilyKey") || "editorial";
  const density = useCtl<string>("densityKey") || "normal";
  const scale = useCtl<number>("fontScale") || 1;
  const themes = [
    { k: "day", label: t(lang, "日光", "Daylight") },
    { k: "graphite", label: t(lang, "石墨", "Graphite") },
    { k: "noir", label: t(lang, "极夜", "Noir") },
    { k: "midnight", label: t(lang, "午夜蓝", "Midnight") },
  ];
  const accents = [
    { k: "warm", label: t(lang, "暖米", "Warm") },
    { k: "clay", label: t(lang, "暖砂", "Clay") },
    { k: "steel", label: t(lang, "冷钢", "Steel") },
    { k: "celadon", label: t(lang, "青瓷", "Celadon") },
    { k: "neutral", label: t(lang, "中性", "Neutral") },
  ];
  const fonts = [
    { k: "editorial", label: t(lang, "编辑体", "Editorial"), desc: t(lang, "衬线正文", "Serif body") },
    { k: "modern", label: t(lang, "现代", "Modern"), desc: t(lang, "无衬线", "Sans-serif") },
    { k: "mono", label: t(lang, "等宽", "Mono"), desc: t(lang, "代码风格", "Code-like") },
  ];
  return (
    <>
      <Section title={t(lang, "主题", "Theme")}>
        <div className="st-theme-grid">
          {themes.map((x) => (
            <button key={x.k} className={cx("st-theme", theme === x.k && "is-on")} onClick={() => set("setAppTheme", x.k)}>
              <span className="st-theme-prev" data-k={x.k}>
                <span className="st-tp-side"><i /><i /><i /></span>
                <span className="st-tp-main">
                  <span className="st-tp-bubble" />
                  <span className="st-tp-line" /><span className="st-tp-line is-short" />
                  <span className="st-tp-input" />
                </span>
              </span>
              <span className="st-theme-label">
                {theme === x.k && <Check size={13} />}{x.label}
              </span>
            </button>
          ))}
        </div>
        <Row label={t(lang, "强调色", "Accent")} desc={t(lang, "选中态、指示点与主要按钮的颜色。", "Used for selection, indicators and primary actions.")}>
          <div className="st-swatches">
            {accents.map((a) => (
              <button key={a.k} className={cx("st-swatch", accent === a.k && "is-on")} data-k={a.k} title={a.label} aria-label={a.label}
                onClick={() => set("setAccentKey", a.k)}>
                {accent === a.k && <Check size={12} />}
              </button>
            ))}
          </div>
        </Row>
      </Section>
      <Section title={t(lang, "文字", "Text")}>
        <div className="st-font-grid">
          {fonts.map((f) => (
            <button key={f.k} className={cx("st-font", font === f.k && "is-on")} data-k={f.k} onClick={() => set("setFontFamilyKey", f.k)}>
              <span className="st-font-aa">Aa</span>
              <span className="st-font-label">{f.label}</span>
              <span className="st-font-desc">{f.desc}</span>
            </button>
          ))}
        </div>
        <Row label={t(lang, "界面密度", "Density")} desc={t(lang, "间距与行高的松紧，不改字号。", "Spacing and line height; text size is unchanged.")}>
          <Segmented value={density} onChange={(k) => set("setDensityKey", k)} options={[
            { key: "compact", label: t(lang, "紧凑", "Compact") },
            { key: "normal", label: t(lang, "标准", "Standard") },
            { key: "roomy", label: t(lang, "宽松", "Roomy") },
          ]} />
        </Row>
        <Row stack label={t(lang, "字号", "Text size")} desc={t(lang, "整个界面的字号缩放（70%–160%）。", "Scales all interface text (70%–160%).")}>
          <FontScaleControl scale={scale} />
          {scale !== 1 && <Button size="sm" variant="ghost" onClick={() => set("setFontScale", 1)}>{t(lang, "重置为 100%", "Reset to 100%")}</Button>}
        </Row>
      </Section>
    </>
  );
}

/* ---------------- 会话 ---------------- */

export function SessionsPage() {
  const lang = useLang();
  const askDelete = useCtl<boolean>("askDeleteSession");
  const confirm = useCtl<boolean>("confirmMode");
  const [allowed, setAllowed] = useState<string[]>([]);
  const load = () => rpcSafe<string[]>([], "sessionAllowedTools").then(setAllowed);
  useEffect(() => {
    load();
  }, [confirm]);
  useSignal("sessionsChanged", load);
  return (
    <>
      <Section title={t(lang, "会话", "Sessions")}>
        <Row label={t(lang, "删除会话前需确认", "Confirm before deleting a session")}
          desc={t(lang, "关闭后删除会话不再弹确认框。在删除弹窗里勾选「不再询问」也会关掉这里。", "Turn off to delete without a prompt. Choosing “Don't ask again” in the dialog also turns this off.")}>
          <Switch checked={!!askDelete} onChange={(v) => set("setAskDeleteSession", v)} label="ask delete" />
        </Row>
        <Row label={t(lang, "导出当前对话", "Export current conversation")} desc={t(lang, "把当前会话导出为 Markdown 文件。", "Save the current conversation as Markdown.")}>
          <Button size="sm" variant="secondary" onClick={() => set("menuAction", "export")}>{t(lang, "导出…", "Export…")}</Button>
        </Row>
      </Section>
      <Section title={t(lang, "本会话已始终允许的工具", "Always-allowed tools in this session")}
        actions={allowed.length > 0 && (
          <Button size="sm" variant="ghost" onClick={() => rpc("clearSessionAllowedTools").then(load)}>{t(lang, "全部重置", "Reset all")}</Button>
        )}>
        {allowed.length === 0 ? (
          <div className="st-hint">{t(lang, "还没有。在确认卡上选「本会话始终允许」后会出现在这里。", "None yet. Tools you mark “Always allow this session” on a confirmation card appear here.")}</div>
        ) : (
          <div className="st-chips">{allowed.map((x) => <span key={x} className="st-chip kit-mono">{x}</span>)}</div>
        )}
      </Section>
      <Section title={t(lang, "工作区", "Workspace")}>
        <Row label={t(lang, "项目工作区", "Project workspaces")} desc={t(lang, "为 .hip 工程绑定专属规范，导出/导入配置包。", "Bind instructions to .hip projects; export or import a config bundle.")}>
          <Button size="sm" variant="secondary" onClick={() => openDialog("project")}><FolderKanban size={13} />{t(lang, "管理", "Manage")}</Button>
        </Row>
        <Row label={t(lang, "模板库", "Template library")} desc={t(lang, "Meshy 与 Houdini 起手式，以及你保存的提示词。", "Meshy and Houdini starters plus your saved prompts.")}>
          <Button size="sm" variant="secondary" onClick={() => openDialog("templates")}><LayoutTemplate size={13} />{t(lang, "打开", "Open")}</Button>
        </Row>
        <Row label={t(lang, "值班任务", "Watch tasks")} desc={t(lang, "定时巡检 Houdini、监听 Meshy 任务或定时发送提示词。", "Scheduled Houdini checks, Meshy watchers or timed prompts.")}>
          <Button size="sm" variant="secondary" onClick={() => openPanel("watch")}><Timer size={13} />{t(lang, "打开", "Open")}</Button>
        </Row>
      </Section>
    </>
  );
}

/* ---------------- 更新 ---------------- */

export function UpdatesPage() {
  const lang = useLang();
  const version = useCtl<string>("appVersion");
  const state = useCtl<string>("updateState") || "";
  const text = useCtl<string>("updateText") || "";
  const progress = useCtl<number>("updateProgress") || 0;
  const silent = useCtl<boolean>("autoSilentUpdate");
  const [checking, setChecking] = useState(false);
  useEffect(() => setChecking(false), [state, text]);
  const busy = state === "downloading" || state === "installing" || state === "waiting";
  const stateLabel: Record<string, [string, string]> = {
    available: [t(lang, "有新版本", "Update available"), "accent"],
    downloading: [t(lang, "下载中", "Downloading"), "info"],
    waiting: [t(lang, "等待中", "Waiting"), "info"],
    installing: [t(lang, "安装中", "Installing"), "info"],
    staged: [t(lang, "已就绪，重启生效", "Ready — restart to apply"), "ok"],
    error: [t(lang, "更新失败", "Update failed"), "danger"],
    failed: [t(lang, "更新失败", "Update failed"), "danger"],
  };
  const sl = stateLabel[state];
  return (
    <>
      <Section title={t(lang, "版本", "Version")}>
        <Row label={`Houdini Agent ${version || ""}`}
          desc={text || (state ? "" : t(lang, "检查是否有新版本。", "Check whether a newer version is available."))}>
          {sl && <Badge tone={sl[1] as any}>{sl[0]}</Badge>}
          {state === "available" && <Button size="sm" variant="primary" onClick={() => set("startUpdate")}>{t(lang, "立即更新", "Update now")}</Button>}
          {state === "staged" && <Button size="sm" variant="primary" onClick={() => set("startUpdate")}>{t(lang, "立即重启更新", "Restart to update")}</Button>}
          {(state === "available" || state === "staged" || state === "error" || state === "failed") && (
            <Button size="sm" variant="ghost" onClick={() => set("dismissUpdate")}>{t(lang, "忽略", "Dismiss")}</Button>
          )}
          {!busy && state !== "available" && state !== "staged" && (
            <Button size="sm" variant="secondary" disabled={checking} onClick={() => {
              setChecking(true);
              set("menuAction", "update");
              window.setTimeout(() => setChecking(false), 8000);
            }}>{checking && <Spinner size={12} />}{t(lang, "检查更新", "Check for updates")}</Button>
          )}
        </Row>
        {busy && (
          <div className="st-update-progress"><Progress value={progress / 100} tone="info" /><span className="kit-muted">{progress}%</span></div>
        )}
      </Section>
      <Section title={t(lang, "自动更新", "Automatic updates")}>
        <Row label={t(lang, "后台自动静默更新", "Silent background updates")}
          desc={t(lang, "在后台下载并校验新版本，重启或重新打开应用即自动生效。", "Download and verify new versions in the background; they apply on the next restart.")}>
          <Switch checked={!!silent} onChange={(v) => set("setAutoSilentUpdate", v)} label="silent update" />
        </Row>
      </Section>
    </>
  );
}

/* ---------------- 关于 ---------------- */

export function AboutPage() {
  const lang = useLang();
  const version = useCtl<string>("appVersion");
  const provider = useCtl<string>("providerLabel");
  const model = useCtl<string>("model");
  const inst = useCtl<string>("activeInstanceLabel");
  const connected = useCtl<boolean>("houdiniConnected");
  return (
    <>
      <div className="st-about">
        <div className="st-about-mark">H</div>
        <div>
          <div className="st-about-name">Houdini Agent</div>
          <div className="kit-muted kit-mono">v{version}</div>
        </div>
      </div>
      <Section title={t(lang, "当前状态", "Status")}>
        <Row label={t(lang, "模型", "Model")}><span className="kit-mono kit-muted">{provider} · {model}</span></Row>
        <Row label="Houdini">
          <Badge tone={connected ? "ok" : "muted"}>{connected ? (inst || t(lang, "已连接", "Connected")) : t(lang, "未连接", "Not connected")}</Badge>
        </Row>
      </Section>
      <Section title={t(lang, "本地数据", "Local data")}>
        <Row label={t(lang, "缓存位置", "Cache location")} desc={t(lang, "会话历史、Meshy 资产与日志所在目录。", "Where sessions, Meshy assets and logs are stored.")}>
          <Button size="sm" variant="secondary" onClick={() => set("menuAction", "cache")}>{t(lang, "查看", "Show")}</Button>
        </Row>
        <Row label={t(lang, "当前工程目录", "Current project folder")} desc={t(lang, "在文件管理器中打开当前 .hip 所在目录。", "Open the current .hip folder in the file manager.")}>
          <Button size="sm" variant="secondary" onClick={() => set("openHipFolder")}>{t(lang, "打开", "Open")}</Button>
        </Row>
      </Section>
      <div className="st-hint">
        {t(lang, "界面字体：Inter、Source Serif 4、JetBrains Mono（SIL Open Font License）。", "Interface fonts: Inter, Source Serif 4, JetBrains Mono (SIL Open Font License).")}
      </div>
    </>
  );
}
