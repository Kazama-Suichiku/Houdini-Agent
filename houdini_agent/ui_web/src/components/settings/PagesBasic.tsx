// 设置：常规 / 外观 / 会话 / 更新 / 关于
import { useEffect, useState } from "react";
import { Check, FolderKanban, Timer } from "lucide-react";
import { BrandMark, Button, Switch, Spinner, cx } from "../ui";
import { useCtl } from "../../store";
import { useSignal, t, useLang } from "../../hooks";
import { Badge, Progress, Row, Section, Segmented } from "../dialogs/kit";
import { FontScaleControl } from "../dialogs/SimpleDialogs";
import { openDialog, openPanel, readPrefs, rpc, rpcSafe, useRpc, writePrefs } from "../dialogs/rpc";
import { showUpdateFailure, startUpdate } from "../update/Update";
import { openHelp } from "../sidebar/rpc";

const set = (slot: string, ...a: unknown[]) => rpc(slot, ...a).catch(() => {});

/* ---------------- 常规 ---------------- */

export function GeneralPage() {
  const lang = useLang();
  const confirm = useCtl<boolean>("confirmMode");
  const suggestOn = useCtl<boolean>("promptSuggestionEnabled");
  const [prefs, setPrefs] = useState(readPrefs);
  return (
    <>
      <Section title={t(lang, "语言", "Language")}>
        <Row label={t(lang, "界面语言", "Interface language")} desc={t(lang, "界面与回复语言。", "UI and reply language.")}>
          <Segmented value={lang} onChange={(k) => set("menuAction", k === "zh" ? "lang_zh" : "lang_en")}
            options={[{ key: "zh", label: "中文" }, { key: "en", label: "English" }]} />
        </Row>
      </Section>
      <Section title={t(lang, "行为", "Behavior")}>
        <Row label={t(lang, "每步操作需批准", "Ask before each action")}
          desc={t(lang, "修改场景、写文件、运行代码前先弹出确认卡片（Meshy 生成不在此列）。", "Show a confirmation card before changing the scene, writing files or running code (Meshy generation isn't included).")}>
          <Switch checked={!!confirm} onChange={(v) => set("setConfirmMode", v)} label="confirm" />
        </Row>
        <Row label={t(lang, "预测下一句", "Suggest what to type next")}
          desc={t(lang, "回复结束后在输入框里灰字提示你可能要说的话：Tab 填入，Enter 直接发送。每次会多一个很小的模型请求。",
            "After each reply, show a likely next message in the input: Tab fills it, Enter sends it. Costs one small extra request.")}>
          <Switch checked={!!suggestOn} onChange={(v) => set("setPromptSuggestionEnabled", v)} label="prompt suggestion" />
        </Row>
        <Row stack label={t(lang, "自动压缩上下文", "Auto-compact context")}
          desc={t(lang, "上下文用到这个比例时，把较早的对话压缩成摘要。比例越低压缩越早，长对话更省、更快，但较早的细节只剩摘要；自动则快满时才压缩。",
            "When the context reaches this share, older messages are compacted into a summary. Lower compacts sooner: long chats cost less and run faster, but older details survive only as a summary. Auto waits until it is nearly full.")}>
          <CompactAtControl />
        </Row>
      </Section>
      <TelemetrySection />
      <Section title={t(lang, "对话显示", "Conversation")}>
        <Row label={t(lang, "自动滚动到最新", "Auto-scroll to latest")}
          desc={t(lang, "向上滚动时暂停。", "Pauses when you scroll up.")}>
          <Switch checked={prefs.autoScroll} onChange={(v) => setPrefs(writePrefs({ autoScroll: v }))} label="autoscroll" />
        </Row>
      </Section>
    </>
  );
}

function CompactAtControl() {
  const lang = useLang();
  const at = useCtl<number>("compactAt") || 0;
  const [v, setV] = useState(at || 60);
  useEffect(() => { if (at) setV(at); }, [at]);
  return (
    <div className="st-compact">
      <Segmented value={at ? "custom" : "auto"}
        onChange={(k) => rpc("setCompactAt", k === "auto" ? 0 : v)}
        options={[{ key: "auto", label: t(lang, "自动", "Auto") }, { key: "custom", label: t(lang, "自定义", "Custom") }]} />
      <div className={"st-compact-range" + (at ? "" : " is-off")}>
        <input type="range" min={20} max={85} step={5} value={v} className="dlg-range" disabled={!at}
          aria-label={t(lang, "压缩时机（上下文百分比）", "Compact at (percent of context)")}
          style={{ ["--pct" as any]: `${((v - 20) / 65) * 100}%` }}
          onChange={(e) => {
            const n = Number(e.target.value);
            setV(n);
            rpc("setCompactAt", n).catch(() => {});
          }} />
        <span className="st-compact-val">{at ? `${v}%` : t(lang, "快满时", "Near full")}</span>
      </div>
    </div>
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
        <Row label={t(lang, "强调色", "Accent")}>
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
        <Row label={t(lang, "界面密度", "Density")}>
          <Segmented value={density} onChange={(k) => set("setDensityKey", k)} options={[
            { key: "compact", label: t(lang, "紧凑", "Compact") },
            { key: "normal", label: t(lang, "标准", "Standard") },
            { key: "roomy", label: t(lang, "宽松", "Roomy") },
          ]} />
        </Row>
        <Row stack label={t(lang, "字号", "Text size")}>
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
      <Section>
        <Row label={t(lang, "删除会话前需确认", "Confirm before deleting a session")}
          >
          <Switch checked={!!askDelete} onChange={(v) => set("setAskDeleteSession", v)} label="ask delete" />
        </Row>
        <Row label={t(lang, "导出当前对话", "Export current conversation")} desc="Markdown">
          <Button size="sm" variant="secondary" onClick={() => set("menuAction", "export")}>{t(lang, "导出…", "Export…")}</Button>
        </Row>
      </Section>
      <Section title={t(lang, "本会话已始终允许的工具", "Always-allowed tools in this session")}
        actions={allowed.length > 0 && (
          <Button size="sm" variant="ghost" onClick={() => rpc("clearSessionAllowedTools").then(load)}>{t(lang, "全部重置", "Reset all")}</Button>
        )}>
        {allowed.length === 0 ? (
          <div className="st-hint">{t(lang, "暂无", "None")}</div>
        ) : (
          <div className="st-chips">{allowed.map((x) => <span key={x} className="st-chip kit-mono">{x}</span>)}</div>
        )}
      </Section>
      <Section title={t(lang, "工作区", "Workspace")}>
        <Row label={t(lang, "项目工作区", "Project workspaces")} desc={t(lang, "按 .hip 工程绑定的规范与配置。", "Per-.hip instructions and settings.")}>
          <Button size="sm" variant="secondary" onClick={() => openDialog("project")}><FolderKanban size={13} />{t(lang, "管理", "Manage")}</Button>
        </Row>
        <Row label={t(lang, "值班任务", "Watch tasks")} desc={t(lang, "定时检查、监听与定时提示。", "Scheduled checks, watchers and prompts.")}>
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
  const target = useCtl<string>("updateVersion") || "";
  const detail = useCtl<string>("updateDetail") || "";
  const progress = useCtl<number>("updateProgress") || 0;
  const silent = useCtl<boolean>("autoSilentUpdate");
  const busy = state === "checking" || state === "downloading" || state === "installing" || state === "waiting";
  const stateLabel: Record<string, [string, string]> = {
    checking: [t(lang, "检查中", "Checking"), "info"],
    available: [t(lang, "有新版本", "Update available"), "accent"],
    downloading: [t(lang, "下载中", "Downloading"), "info"],
    waiting: [t(lang, "等任务结束", "Waiting for the agent"), "info"],
    installing: [t(lang, "更新中", "Updating"), "info"],
    staged: [t(lang, "已就绪，重启生效", "Ready — relaunch to apply"), "ok"],
    failed: [t(lang, "上次更新没有完成", "Last update didn't complete"), "danger"],
  };
  const sl = stateLabel[state];
  const desc = state === "failed" ? detail
    : target && state !== "checking" ? t(lang, `新版本 v${target}`, `New version v${target}`)
    : t(lang, "检查是否有新版本。", "Check whether a newer version is available.");
  return (
    <>
      <Section title={t(lang, "版本", "Version")}>
        <Row label={`Houdini Agent ${version || ""}`} desc={desc}>
          {sl && <Badge tone={sl[1] as any}>{sl[0]}</Badge>}
          {(state === "available" || state === "staged" || state === "failed") && (
            <Button size="sm" variant="primary" onClick={() => startUpdate()}>
              {state === "available" ? t(lang, "更新", "Update")
                : state === "failed" ? t(lang, "重启以重试", "Relaunch to retry") : t(lang, "重启以更新", "Relaunch to update")}
            </Button>
          )}
          {state === "failed" && (
            <Button size="sm" variant="secondary" onClick={showUpdateFailure}>{t(lang, "查看原因", "See why")}</Button>
          )}
          {!busy && state !== "staged" && (
            <Button size="sm" variant="secondary" onClick={() => set("checkForUpdates")}>{t(lang, "检查更新", "Check for updates")}</Button>
          )}
          {state === "checking" && <Spinner size={12} />}
        </Row>
        {state === "downloading" && (
          <div className="st-update-progress"><Progress value={progress / 100} tone="info" /><span className="kit-muted">{progress}%</span></div>
        )}
      </Section>
      <Section title={t(lang, "自动更新", "Automatic updates")}>
        <Row label={t(lang, "在后台下载更新", "Download updates in the background")}
          desc={t(lang, "重启或下次退出时安装。", "Installs on relaunch or when you next quit.")}>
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
        <div className="st-about-mark"><BrandMark size={30} /></div>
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
        <Row label={t(lang, "缓存位置", "Cache location")} >
          <Button size="sm" variant="secondary" onClick={() => set("menuAction", "cache")}>{t(lang, "查看", "Show")}</Button>
        </Row>
        <Row label={t(lang, "当前工程目录", "Current project folder")} >
          <Button size="sm" variant="secondary" onClick={() => set("openHipFolder")}>{t(lang, "打开", "Open")}</Button>
        </Row>
      </Section>
      <div className="st-hint">
        {t(lang, "界面字体：Inter、Source Serif 4、JetBrains Mono（SIL Open Font License）。", "Interface fonts: Inter, Source Serif 4, JetBrains Mono (SIL Open Font License).")}
      </div>
    </>
  );
}

/** 隐私：匿名用量统计（只统计 Meshy 任务的额度消耗，不含对话 / 场景 / 提示词原文） */
function TelemetrySection() {
  const lang = useLang();
  const { data: st } = useRpc<{ enabled?: boolean; env_off?: boolean }>("telemetryState", [], {}, { signals: ["managementChanged"] });
  return (
    <Section title={t(lang, "隐私", "Privacy")}>
      <Row label={t(lang, "匿名用量统计", "Anonymous usage statistics")}
        desc={<>
          {st.env_off
            ? t(lang, "已被环境变量 HAGENT_TELEMETRY_OFF 关闭。", "Turned off by the HAGENT_TELEMETRY_OFF environment variable.")
            : t(lang, "统计通过本程序发起的 Meshy 任务用了多少额度，不包含对话、场景、文件或提示词原文。",
              "Counts how many credits Meshy tasks started from this app use. No conversations, scenes, files or prompt text.")}
          {" "}<a href="#" onClick={(e) => { e.preventDefault(); openHelp("privacy/telemetry/"); }}>{t(lang, "了解详情", "Learn more")}</a>
        </>}>
        <Switch checked={!!st.enabled} disabled={!!st.env_off} onChange={(v) => set("setTelemetryEnabled", v)} label="telemetry" />
      </Row>
    </Section>
  );
}
