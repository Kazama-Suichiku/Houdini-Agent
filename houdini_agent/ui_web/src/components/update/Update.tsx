// 应用更新（对齐 Claude 桌面端）：
// - 侧栏底部的更新卡片（侧栏收起时标题栏小按钮）：下载中 / 重启以更新 / 等任务结束 / 重启以重试；
// - 点击时 Agent 正在工作 → 询问：取消 / 等它完成 / 仍然更新；
// - 升级后首次启动：侧栏提示"已更新到 vX"，点开看这一版的更新说明。
import { useEffect, useState } from "react";
import { create } from "zustand";
import { ArrowUpCircle, Loader2, RotateCcw, Sparkles, X } from "lucide-react";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Button, Dialog, Tooltip, cx } from "../ui";
import { act, query } from "../sidebar/rpc";
import { Markdown } from "../markdown/Markdown";
import "./update.css";

type Lang = "zh" | "en";

interface UpdateUi {
  busyAsk: boolean;
  whatsNew: { version: string; notes: string } | null;
  notesOpen: boolean;
  set: (p: Partial<UpdateUi>) => void;
}
const useUpdateUi = create<UpdateUi>((set) => ({
  busyAsk: false, whatsNew: null, notesOpen: false, set: (p) => set(p),
}));

function useUpdate() {
  return {
    state: useCtl<string>("updateState") || "",
    version: useCtl<string>("updateVersion") || "",
    detail: useCtl<string>("updateDetail") || "",
    progress: Number(useCtl<number>("updateProgress")) || 0,
  };
}

/** 点"重启以更新"：Agent 在工作时先询问 */
export async function startUpdate() {
  const r = await act<string>("startUpdate");
  if (r === "busy") useUpdateUi.getState().set({ busyAsk: true });
}

function label(lang: Lang, state: string, progress: number) {
  switch (state) {
    case "checking": return t(lang, "正在检查更新…", "Checking for updates…");
    case "downloading": return t(lang, `正在下载更新… ${progress}%`, `Downloading update… ${progress}%`);
    case "available": return t(lang, "有新版本", "Update available");
    case "staged": return t(lang, "重启以更新", "Relaunch to update");
    case "waiting": return t(lang, "等任务结束后重启更新", "Updates when the agent finishes");
    case "installing": return t(lang, "正在更新…", "Updating…");
    case "failed": return t(lang, "重启以重试更新", "Relaunch to retry update");
    default: return "";
  }
}

const SPIN = new Set(["checking", "downloading", "waiting", "installing"]);
const PRESSABLE = new Set(["available", "staged", "failed"]);

/** 侧栏底部：更新卡片；没有更新时显示升级后的"新功能"提示 */
export function UpdateCard() {
  const lang = useLang();
  const { state, version, detail, progress } = useUpdate();
  const whatsNew = useUpdateUi((s) => s.whatsNew);
  const set = useUpdateUi((s) => s.set);

  if (!state && whatsNew) {
    return (
      <div className="up-card is-news">
        <button className="up-card-main" onClick={() => set({ notesOpen: true })}>
          <Sparkles className="up-card-icon" />
          <span className="up-card-text">
            <span className="up-card-title">{t(lang, `已更新到 v${whatsNew.version}`, `Updated to v${whatsNew.version}`)}</span>
            <span className="up-card-sub">{t(lang, "看看新功能", "See what's new")}</span>
          </span>
        </button>
        <button className="up-card-x" aria-label={t(lang, "关闭", "Dismiss")}
          onClick={() => { act("dismissWhatsNew"); set({ whatsNew: null }); }}><X /></button>
      </div>
    );
  }
  if (!state) return null;
  const sub = state === "failed" ? (detail || t(lang, "上次更新没有完成", "The last update didn't complete"))
    : version ? `v${version}` : "";
  const body = (
    <>
      {SPIN.has(state) ? <Loader2 className="up-card-icon up-spin" />
        : state === "failed" ? <RotateCcw className="up-card-icon" /> : <ArrowUpCircle className="up-card-icon" />}
      <span className="up-card-text">
        <span className="up-card-title">{label(lang, state, progress)}</span>
        {sub && <span className="up-card-sub" title={sub}>{sub}</span>}
      </span>
    </>
  );
  return (
    <div className={cx("up-card", PRESSABLE.has(state) && "is-action")} role="status">
      {PRESSABLE.has(state)
        ? <button className="up-card-main" onClick={startUpdate}>{body}</button>
        : <div className="up-card-main">{body}</div>}
      {state === "downloading" && <div className="up-card-bar"><span style={{ width: `${Math.max(2, progress)}%` }} /></div>}
      {state === "waiting" && (
        <Tooltip label={t(lang, "取消，不重启", "Cancel the relaunch")}>
          <button className="up-card-x" aria-label={t(lang, "取消", "Cancel")} onClick={() => act("dismissUpdate")}><X /></button>
        </Tooltip>
      )}
    </div>
  );
}

/** 侧栏收起时：标题栏右侧的小按钮（只在可操作 / 进行中时出现） */
export function UpdatePill() {
  const lang = useLang();
  const { state, version, progress } = useUpdate();
  if (!state || state === "checking") return null;
  const text = label(lang, state, progress);
  return (
    <Tooltip label={version ? `${text} · v${version}` : text}>
      <button className={cx("up-pill", PRESSABLE.has(state) && "is-action")}
        disabled={!PRESSABLE.has(state)} onClick={startUpdate}>
        {SPIN.has(state) ? <Loader2 className="up-spin" /> : state === "failed" ? <RotateCcw /> : <ArrowUpCircle />}
        <span>{state === "downloading" ? `${progress}%` : text}</span>
      </button>
    </Tooltip>
  );
}

/** 全局：忙碌确认 + 更新说明弹窗；启动时取一次"本次升级的更新说明" */
export function UpdateDialogs() {
  const lang = useLang();
  const running = !!useCtl<boolean>("running");
  const { busyAsk, whatsNew, notesOpen, set } = useUpdateUi();
  const [url, setUrl] = useState("");

  useEffect(() => {
    query<{ version?: string; notes?: string }>("whatsNew").then((r) => {
      if (r && r.version) set({ whatsNew: { version: String(r.version), notes: String(r.notes || "") } });
    }).catch(() => {});
    query<string>("releasesUrl").then((u) => setUrl(String(u || ""))).catch(() => {});
  }, [set]);

  const closeNotes = () => {
    set({ notesOpen: false, whatsNew: null });
    act("dismissWhatsNew");
  };

  return (
    <>
      <Dialog open={busyAsk} onClose={() => set({ busyAsk: false })} width={460}
        title={t(lang, "Agent 还在工作", "The agent is still working")}
        footer={<>
          <Button variant="ghost" onClick={() => set({ busyAsk: false })}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant="secondary" onClick={() => { set({ busyAsk: false }); act("updateAfterTasks"); }}>
            {t(lang, "等它完成", "Wait for it")}
          </Button>
          <Button variant="primary" onClick={() => { set({ busyAsk: false }); act("updateNow"); }}>
            {t(lang, "仍然更新", "Update anyway")}
          </Button>
        </>}>
        <p className="tr-dialog-text">
          {running
            ? t(lang, "现在重启会中断 Agent 正在执行的任务。也可以等它完成，届时自动重启更新。",
              "Relaunching now interrupts what the agent is doing. You can also wait; the app relaunches when it finishes.")
            : t(lang, "Meshy 后台任务还在进行，现在重启会停止跟踪它们（已提交的任务仍可在资产库里找到）。",
              "Meshy background tasks are still running; relaunching stops tracking them (submitted tasks stay in the library).")}
        </p>
      </Dialog>

      <Dialog open={notesOpen && !!whatsNew} onClose={closeNotes} width={560}
        title={whatsNew ? t(lang, `v${whatsNew.version} 更新了什么`, `What's new in v${whatsNew.version}`) : ""}
        footer={<>
          {url && <Button variant="ghost" onClick={() => act("openExternalUrl", url)}>{t(lang, "查看全部更新记录", "View all releases")}</Button>}
          <Button variant="primary" onClick={closeNotes}>{t(lang, "知道了", "Got it")}</Button>
        </>}>
        <div className="up-notes">
          {whatsNew?.notes
            ? <Markdown text={whatsNew.notes} />
            : <p className="tr-dialog-text">{t(lang, "这一版没有附带更新说明。", "No release notes for this version.")}</p>}
        </div>
      </Dialog>
    </>
  );
}
