// 回复内的各类卡片：节点变更、清单、图片、Meshy、确认、提问、压缩状态行、实时代码、提示条、兜底。
import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  AlertCircle, ArrowRight, Check, ChevronRight, CircleDashed, CircleDot, Clock, CornerUpLeft, Image as ImageIcon,
  AppWindow, ExternalLink, Film, FolderOpen, ListChecks, MessageCircleQuestion, RotateCw, ShieldQuestion, Sparkles, Square,
  StepBack, StepForward, X,
} from "lucide-react";
import type { Block } from "../../types";
import { call, mockMode } from "../../bridge";
import { t, useLang, useSignal } from "../../hooks";
import { useCtl } from "../../store";
import { Button, IconButton, Spinner, Tooltip, cx, pushToast } from "../ui";
import { Markdown } from "../markdown/Markdown";
import { fileUrl, focusNode, useNodeHip } from "../markdown/links";
import { openLightbox } from "./Lightbox";

/* ---------------- 正文 / 提示条 ---------------- */

export const Notice = memo(function Notice({ tone, text, hint }: { tone: "stopped" | "error"; text: string; hint?: string }) {
  const L = useLang();
  if (tone === "stopped") {
    // Claude："You stopped Claude's response"——回复末尾一条淡色标记
    return (
      <div className="tr-notice is-stopped">
        <Square size={11} />
        <span>{t(L, "你停止了回复", "You stopped the response")}</span>
      </div>
    );
  }
  return (
    <div className="tr-notice is-error" role="alert">
      <AlertCircle size={15} />
      <div>
        <div className="tr-notice-text">{text.replace(/^错误[:：]\s*/, "")}</div>
        {hint && <div className="tr-notice-hint">{hint}</div>}
      </div>
    </div>
  );
});

export const ProseBlock = memo(function ProseBlock({ block }: { block: Block }) {
  if (block.notice === "stopped" || block.notice === "error") {
    return <Notice tone={block.notice} text={String(block.md || block.text || "")} hint={block.hint ? String(block.hint) : undefined} />;
  }
  if (typeof block.md === "string") return <Markdown text={block.md} />;
  if (block.text) return <Markdown text={String(block.text)} />;
  return null;
});

/* ---------------- 节点变更 ---------------- */

type Resolved = "" | "kept" | "reverted";

async function resolveOp(opId: string | undefined, kind: "kept" | "reverted"): Promise<boolean> {
  if (!opId) return mockMode;
  try {
    const ok = await call<boolean>(kind === "kept" ? "keepNodeOp" : "undoNodeOp", opId);
    return mockMode ? true : !!ok;
  } catch {
    return false;
  }
}

function splitPaths(p: unknown): string[] {
  if (Array.isArray(p)) return p.map(String).filter(Boolean);
  return String(p || "").split(" · ").map((s) => s.trim()).filter(Boolean);
}

function Badge({ badge }: { badge: string }) {
  const sign = (badge || "+").charAt(0);
  return <span className={cx("tr-badge", sign === "-" ? "is-del" : sign === "~" ? "is-mod" : "is-add")}>{badge || "+0"}</span>;
}

/** 后端已没有待处理的节点操作（pendingOps == 0，例如历史会话）时，不再显示 Keep / Undo */
function useOpsPending(): boolean {
  const n = useCtl<number>("pendingOps");
  return mockMode || Number(n || 0) > 0;
}

function OpLine({ op, state, onResolve }: { op: Block; state: Resolved; onResolve: (k: "kept" | "reverted") => void }) {
  const L = useLang();
  const live = useOpsPending();
  const hip = useNodeHip();
  const paths = splitPaths(op.paths);
  const hasDiff = op.old !== undefined || op.new !== undefined;
  return (
    <div className="tr-op">
      <div className="tr-op-top">
        <Badge badge={String(op.badge || "")} />
        <span className={cx("tr-op-text", hasDiff && "is-mono")}>{op.text}</span>
        {hasDiff && (
          <span className="tr-op-diff">
            <span className="tr-op-old">{String(op.old ?? "")}</span>
            <ArrowRight size={12} />
            <span className="tr-op-new">{String(op.new ?? "")}</span>
          </span>
        )}
        <span className="tr-op-actions">
          {state === "" ? (live && (
            <>
              <Button size="sm" variant="ghost" onClick={() => onResolve("reverted")}>
                <CornerUpLeft size={13} />{t(L, "撤销", "Undo")}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => onResolve("kept")}>
                <Check size={13} />{t(L, "保留", "Keep")}
              </Button>
            </>
          )) : (
            <span className={cx("tr-op-state", state === "kept" && "is-kept")}>
              {state === "kept" ? <><Check size={12} />{t(L, "已保留", "Kept")}</> : <><CornerUpLeft size={12} />{t(L, "已撤销", "Undone")}</>}
            </span>
          )}
        </span>
      </div>
      {paths.length > 0 && (
        <div className="tr-op-paths">
          {paths.map((p, i) => op.app === "unreal" ? (
            <span key={i} className="tr-path">{p}</span>
          ) : (
            <Tooltip key={i} label={t(L, "在 Houdini 中定位", "Show in Houdini")}>
              <button className="tr-path" onClick={() => focusNode(p, hip)}>{p}</button>
            </Tooltip>
          ))}
        </div>
      )}
    </div>
  );
}

export const NodeOpCard = memo(function NodeOpCard({ block }: { block: Block }) {
  const [local, setState] = useState<Resolved>("");
  const state = local || (block.resolved as Resolved) || "";
  useSignal("batchResolved", (kind: string) => setState((s) => s || (kind === "kept" ? "kept" : "reverted")));
  const onResolve = useCallback(async (k: "kept" | "reverted") => {
    if (await resolveOp(block.opId, k)) setState(k);
  }, [block.opId]);
  return <div className="tr-card tr-nodeop"><OpLine op={block} state={state} onResolve={onResolve} /></div>;
});

export const NodeOpGroupCard = memo(function NodeOpGroupCard({ block }: { block: Block }) {
  const L = useLang();
  const ops: Block[] = block.ops || [];
  const [open, setOpen] = useState(false);
  const [res, setRes] = useState<Record<string, Resolved>>({});
  const idOf = (op: Block, i: number) => String(op.opId || i);
  const stateOf = (op: Block, i: number): Resolved => res[idOf(op, i)] || op.resolved || "";
  useSignal("batchResolved", (kind: string) =>
    setRes((m) => {
      const n = { ...m };
      ops.forEach((op, i) => { if (!stateOf(op, i)) n[idOf(op, i)] = kind === "kept" ? "kept" : "reverted"; });
      return n;
    }));
  const counts = useMemo(() => {
    let add = 0, mod = 0, del = 0;
    for (const op of ops) {
      const s = String(op.badge || "").charAt(0);
      if (s === "+") add++;
      else if (s === "-") del++;
      else mod++;
    }
    return { add, mod, del };
  }, [ops]);
  const live = useOpsPending();
  const pending = ops.filter((op, i) => !stateOf(op, i)).length;
  const resolveOne = async (op: Block, i: number, k: "kept" | "reverted") => {
    if (await resolveOp(op.opId, k)) setRes((m) => ({ ...m, [idOf(op, i)]: k }));
  };
  const resolveAll = async (k: "kept" | "reverted") => {
    for (let i = 0; i < ops.length; i++) if (!stateOf(ops[i], i)) await resolveOne(ops[i], i, k);
  };
  return (
    <div className={cx("tr-card tr-nodegroup", open && "is-open")}>
      <div className="tr-card-head is-clickable" onClick={() => setOpen((o) => !o)} role="button" aria-expanded={open}>
        <span className="tr-counts">
          {counts.add > 0 && <span className="tr-badge is-add">+{counts.add}</span>}
          {counts.mod > 0 && <span className="tr-badge is-mod">~{counts.mod}</span>}
          {counts.del > 0 && <span className="tr-badge is-del">-{counts.del}</span>}
        </span>
        <span className="tr-card-title">{t(L, `${ops.length} 项场景变更`, `${ops.length} scene changes`)}</span>
        <span className="tr-op-actions" onClick={(e) => e.stopPropagation()}>
          {pending > 0 && live ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => resolveAll("reverted")}><CornerUpLeft size={13} />{t(L, "全部撤销", "Undo all")}</Button>
              <Button size="sm" variant="secondary" onClick={() => resolveAll("kept")}><Check size={13} />{t(L, "全部保留", "Keep all")}</Button>
            </>
          ) : pending === 0 ? <span className="tr-op-state is-kept"><Check size={12} />{t(L, "已处理", "Resolved")}</span> : null}
        </span>
        <ChevronRight size={14} className={cx("pr-chev", open && "is-open")} />
      </div>
      {open && (
        <div className="tr-card-list">
          {ops.map((op, i) => (
            <OpLine key={i} op={op} state={stateOf(op, i)} onResolve={(k) => resolveOne(op, i, k)} />
          ))}
        </div>
      )}
    </div>
  );
});

/* ---------------- 任务清单 ---------------- */

export const TodoCard = memo(function TodoCard({ block }: { block: Block }) {
  const L = useLang();
  const items: Block[] = block.items || [];
  const done = items.filter((x) => x?.status === "done").length;
  const allDone = items.length > 0 && done === items.length;
  const [override, setOverride] = useState<boolean | null>(null);
  const open = override ?? !allDone;
  return (
    <div className={cx("tr-card tr-todo", open && "is-open")}>
      <div className="tr-card-head is-clickable" onClick={() => setOverride(!open)} role="button" aria-expanded={open}>
        <ListChecks size={15} className={allDone ? "tr-ok" : "tr-muted"} />
        <span className="tr-card-title">{t(L, "任务清单", "To-dos")}</span>
        <span className="tr-card-sub">{done}/{items.length}</span>
        <span className="tr-progress-mini"><span style={{ width: items.length ? `${(done / items.length) * 100}%` : 0 }} /></span>
        <ChevronRight size={14} className={cx("pr-chev", open && "is-open")} />
      </div>
      {open && (
        <ul className="tr-todo-list">
          {items.map((it, i) => {
            const st = it?.status || "pending";
            return (
              <li key={it?.id ?? i} className={cx("tr-todo-item", `is-${st}`)}>
                <span className="tr-todo-mark">
                  {st === "done" ? <Check size={12} /> : st === "in_progress" ? <CircleDot size={13} /> :
                    st === "error" ? <X size={12} /> : <CircleDashed size={13} />}
                </span>
                <span className="tr-todo-text">{it?.text}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
});

/* ---------------- 图片 ---------------- */

export const ImageCard = memo(function ImageCard({ block }: { block: Block }) {
  const src = fileUrl(block.src);
  const [err, setErr] = useState(false);
  if (!src) return null;
  return (
    <figure className="tr-image">
      {err ? (
        <div className="tr-image-missing"><ImageIcon size={18} /><span>{String(block.src).split(/[\\/]/).pop()}</span></div>
      ) : (
        <img src={src} alt="" loading="lazy" decoding="async" onError={() => setErr(true)} data-lightbox="" onClick={() => openLightbox([src])} />
      )}
    </figure>
  );
});

/* ---------------- 视频 / 图片序列 ---------------- */

function fmtDuration(sec: number): string {
  if (!(sec > 0)) return "";
  if (sec < 60) return sec.toFixed(sec < 10 ? 1 : 0) + "s";
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return m + ":" + String(s).padStart(2, "0");
}

const frameAt = (sec: number, fps: number) => Math.floor(sec * fps + 1e-3);

export const VideoCard = memo(function VideoCard({ block }: { block: Block }) {
  const L = useLang();
  const ref = useRef<HTMLVideoElement>(null);
  const [broken, setBroken] = useState(false);
  const [frame, setFrame] = useState(0);
  const [stale, setStale] = useState(false);
  const state = String(block.state || "preparing");
  const isSeq = !!block.seq;
  const fps = Number(block.fps) || 0;
  const src = String(block.src || "");
  const name = String(block.name || src.split(/[\\/]/).pop() || "");
  const play = state === "ready" ? fileUrl(block.play) : "";
  const total = fps && Number(block.duration) ? Math.max(1, Math.round(Number(block.duration) * fps)) : 0;
  const w = Number(block.width) || 0, h = Number(block.height) || 0;
  const meta = [w && h ? `${w}×${h}` : "", fps ? `${+fps.toFixed(3)} fps` : "",
    isSeq && block.frames ? t(L, `${block.frames} 帧`, `${block.frames} frames`) : "", fmtDuration(Number(block.duration))]
    .filter(Boolean).join("  ·  ");

  // 生成途中关掉了 App：卡片会一直停在「正在生成」，过一会儿给出重试
  useEffect(() => {
    setStale(false);
    if (state !== "preparing") return;
    const id = window.setTimeout(() => setStale(true), 30000);
    return () => window.clearTimeout(id);
  }, [state, block.vid]);
  useEffect(() => { setBroken(false); setFrame(0); }, [play]);

  const retry = useCallback(() => {
    setBroken(false);
    setStale(false);
    call("retryVideoPreview", JSON.stringify({ vid: block.vid, src, fps: Number(block.reqFps) || 0 })).catch(() => undefined);
  }, [block.vid, block.reqFps, src]);
  const step = useCallback((d: number) => {
    const v = ref.current;
    if (!v || !fps) return;
    v.pause();
    const last = Math.max(0, (v.duration || 0) - 0.5 / fps);
    // 落在帧的中间，避免浮点误差停在上一帧
    v.currentTime = Math.min(last, Math.max(0, (frameAt(v.currentTime, fps) + d + 0.5) / fps));
  }, [fps]);
  const onKey = useCallback((e: React.KeyboardEvent) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      step(e.key === "ArrowLeft" ? -1 : 1);
    }
  }, [step]);
  const sync = useCallback((e: React.SyntheticEvent<HTMLVideoElement>) => {
    if (fps) setFrame(frameAt(e.currentTarget.currentTime, fps));
  }, [fps]);

  let stage: ReactNode;
  if (state === "ready" && play && !broken) {
    stage = (
      <video ref={ref} src={play} controls loop playsInline preload="metadata" muted={!block.audio}
        onKeyDown={onKey} onError={() => setBroken(true)} onTimeUpdate={sync} onSeeked={sync} />
    );
  } else if (state === "preparing" && !stale) {
    stage = (
      <div className="tr-video-state">
        <Spinner size={16} />
        <span>{isSeq ? t(L, "正在把图片序列做成预览视频…", "Turning the image sequence into a preview…")
          : t(L, "正在生成预览…", "Preparing the preview…")}</span>
      </div>
    );
  } else {
    const msg = broken ? t(L, "预览文件已被清理，重新生成即可。", "The preview file was cleaned up. Generate it again.")
      : state === "preparing" ? t(L, "预览没有生成完。", "The preview didn't finish.")
      : String(block.error || t(L, "生成预览失败", "Couldn't prepare the preview"));
    stage = (
      <div className="tr-video-state is-error">
        <AlertCircle size={16} style={{ flex: "none" }} />
        <span>{msg}</span>
        <Button size="sm" variant="ghost" onClick={retry}><RotateCw size={13} />{t(L, "重试", "Retry")}</Button>
      </div>
    );
  }

  return (
    <figure className="tr-video">
      <div className="tr-video-stage" style={{ aspectRatio: w && h ? `${w} / ${h}` : "16 / 9" }}>{stage}</div>
      <figcaption className="tr-video-bar">
        <Film size={14} className="tr-video-icon" />
        <span className="tr-video-title">
          <span className="tr-video-name" title={src}>{name}</span>
          {meta && <span className="tr-video-meta">{meta}</span>}
        </span>
        <span className="tr-video-actions">
          {state === "ready" && !broken && fps > 0 && (
            <>
              <IconButton size="sm" icon={<StepBack />} label={t(L, "上一帧", "Previous frame")} shortcut="←" onClick={() => step(-1)} />
              <span className="tr-video-frame">{total ? `${Math.min(frame + 1, total)} / ${total}` : frame + 1}</span>
              <IconButton size="sm" icon={<StepForward />} label={t(L, "下一帧", "Next frame")} shortcut="→" onClick={() => step(1)} />
            </>
          )}
          {!isSeq && (
            <IconButton size="sm" icon={<ExternalLink />} label={t(L, "用系统播放器打开", "Open in the default player")}
              onClick={() => call("openMediaExternal", src).catch(() => undefined)} />
          )}
          <IconButton size="sm" icon={<FolderOpen />} label={t(L, "在文件夹中显示", "Show in folder")}
            onClick={() => call("revealMedia", isSeq ? String(block.first || src) : src).catch(() => undefined)} />
        </span>
      </figcaption>
    </figure>
  );
});

/* ---------------- 概念图（旧画廊块，只读展示） ---------------- */

export const ConceptCard = memo(function ConceptCard({ block }: { block: Block }) {
  const L = useLang();
  const imgs: string[] = (block.images || []).map((x: any) => fileUrl(typeof x === "string" ? x : x?.image)).filter(Boolean);
  const phase = String(block.phase || "");
  const running = phase === "gen" || phase === "";
  return (
    <div className="tr-card tr-concept">
      <div className="tr-card-head">
        <Sparkles size={15} className="tr-accent" />
        <span className="tr-card-title">{t(L, "生成图片", "Image generation")}</span>
        {block.model && <span className="tr-card-sub tr-mono">{block.model}</span>}
        <span className="tr-card-right">
          {running ? <><Spinner size={12} /><span className="tr-card-sub">{block.progress || 0}%</span></> :
            phase === "done" ? <Check size={14} className="tr-ok" /> :
            phase === "background" ? <span className="tr-card-sub">{t(L, "后台运行中", "In background")}</span> :
            <span className="tr-card-sub">{t(L, "已取消", "Cancelled")}</span>}
        </span>
      </div>
      <div className="tr-card-body">
        {block.prompt && <div className="tr-concept-prompt">{block.prompt}</div>}
        {imgs.length > 0 && (
          <div className="tr-thumbs">
            {imgs.map((s, i) => <img key={i} src={s} alt="" loading="lazy" decoding="async" data-lightbox="" onClick={() => openLightbox(imgs, i)} />)}
          </div>
        )}
        {block.note && <div className="tr-card-note">{block.note}</div>}
      </div>
    </div>
  );
});

/* ---------------- Meshy ---------------- */

export const MeshyCard = memo(function MeshyCard({ block }: { block: Block }) {
  const L = useLang();
  const done = !!block.done;
  const ok = block.ok === undefined ? true : !!block.ok;
  const bg = !!block.background;
  const prog = Number(block.progress || 0);
  const op = String(block.op || "");
  const backgroundable = !!block.backgroundable && !done && !!op;
  const thumb = block.thumb ? fileUrl(block.thumb) : "";
  // 生图：按张数排格子，生成一张填一张，点击放大
  const count = Number(block.count || 0);
  const imgs: { path: string; prompt?: string }[] = Array.isArray(block.images) ? block.images : [];
  if (count > 0 || imgs.length > 0) {
    const srcs = imgs.map((x) => fileUrl(String(x.path)));
    const slots = done ? imgs.length : Math.max(count, imgs.length);
    return (
      <div className="tr-card tr-meshy">
        <div className="tr-card-head">
          <Sparkles size={15} className="tr-accent" />
          <span className="tr-card-title">Meshy</span>
          <span className="tr-card-sub tr-mono">{String(block.tool || "").replace(/^meshy_/, "")}</span>
          <span className="tr-card-right">
            {!done ? <span className="tr-card-sub">{imgs.length}/{slots}</span> :
              bg ? <span className="tr-card-sub">{t(L, "已转入后台", "Moved to background")}</span> :
              ok ? <Check size={14} className="tr-ok" /> : <AlertCircle size={14} className="tr-warn" />}
          </span>
        </div>
        <div className="tr-card-body">
          {slots > 0 && (
            <div className={cx("tr-meshy-grid", slots === 1 && "is-one")}>
              {Array.from({ length: slots }, (_, k) => (k < srcs.length ? (
                <img key={k} src={srcs[k]} alt="" loading="lazy" title={imgs[k]?.prompt || ""}
                  data-lightbox="" onClick={() => openLightbox(srcs, k)} />
              ) : (
                <div key={k} className="tr-meshy-slot" />
              )))}
            </div>
          )}
          {backgroundable && (
            <div className="tr-meshy-bg">
              <span>{t(L, "耗时较久？可转入后台，完成后自动通知", "Taking a while? Move it to the background and get notified when done")}</span>
              <Button size="sm" variant="secondary" onClick={() => call("backgroundMeshyTask", op).catch(() => undefined)}>
                {t(L, "转入后台", "Run in background")}
              </Button>
            </div>
          )}
          {done && block.summary && <div className={cx("tr-meshy-summary", !ok && "is-warn")}>{block.summary}</div>}
        </div>
      </div>
    );
  }
  return (
    <div className="tr-card tr-meshy">
      <div className="tr-card-head">
        <Sparkles size={15} className="tr-accent" />
        <span className="tr-card-title">Meshy</span>
        <span className="tr-card-sub tr-mono">{String(block.tool || "").replace(/^meshy_/, "")}</span>
        <span className="tr-card-right">
          {!done ? <span className="tr-card-sub tr-mono">{prog}%</span> :
            bg ? <span className="tr-card-sub">{t(L, "已转入后台", "Moved to background")}</span> :
            ok ? <Check size={14} className="tr-ok" /> : <AlertCircle size={14} className="tr-warn" />}
        </span>
      </div>
      {!done && (
        <div className="tr-card-body">
          <div className="tr-meshy-stage"><span className="shimmer-text">{block.stage || "…"}</span></div>
          <div className="tr-progress"><span style={{ width: `${Math.max(2, Math.min(100, prog))}%` }} /></div>
          {backgroundable && (
            <div className="tr-meshy-bg">
              <span>{t(L, "耗时较久？可转入后台，完成后自动通知", "Taking a while? Move it to the background and get notified when done")}</span>
              <Button size="sm" variant="secondary" onClick={() => call("backgroundMeshyTask", op).catch(() => undefined)}>
                {t(L, "转入后台", "Run in background")}
              </Button>
            </div>
          )}
        </div>
      )}
      {done && (thumb || block.summary) && (
        <div className="tr-card-body">
          {ok && thumb && <img className="tr-meshy-thumb" src={thumb} alt="" loading="lazy" data-lightbox="" onClick={() => openLightbox([thumb])} />}
          {block.summary && <div className={cx("tr-meshy-summary", !ok && "is-warn")}>{block.summary}</div>}
        </div>
      )}
    </div>
  );
});

/* ---------------- 执行前确认 ---------------- */

/** 已结束的卡片前面的小图标；expired = 一直没人点，或重启后没有工具在等它 */
function cardMark(state: string): ReactNode {
  if (state === "confirmed") return <Check size={13} className="tr-ok" />;
  if (state === "stopped") return <Square size={11} />;
  return state === "expired" ? <Clock size={12} /> : <X size={13} />;
}

export const ConfirmCard = memo(function ConfirmCard({ block }: { block: Block }) {
  const L = useLang();
  const state = String(block.state || "pending");
  const [busy, setBusy] = useState(false);
  const act = (fn: () => Promise<unknown>) => {
    setBusy(true);
    fn().catch(() => undefined).finally(() => setBusy(false));
  };
  const launch = block.launch as { app?: string; title?: string; detail?: string } | undefined;
  if (launch) {
    if (state !== "pending") {
      return (
        <div className="tr-resolved-line">
          {cardMark(state)}
          <span>{state === "confirmed" ? t(L, "已同意打开", "Opened") : state === "stopped" ? t(L, "已停止，未打开", "Stopped, not opened")
            : state === "expired" ? t(L, "已失效，未打开", "Expired, not opened") : t(L, "没有打开", "Not opened")}</span>
          <span className="tr-faint">· {String(launch.title || "").replace(/[？?]$/, "")}</span>
        </div>
      );
    }
    return (
      <div className="tr-card tr-confirm tr-launch">
        <div className="tr-card-head">
          <AppWindow size={15} className="tr-warn" />
          <span className="tr-card-title">{launch.title}</span>
        </div>
        <div className="tr-card-body">
          {launch.detail && <div className="tr-launch-detail">{launch.detail}</div>}
          <div className="tr-card-actions">
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => call("resolveConfirm", block.cid, false))}>
              {t(L, "不打开", "Don't open")}
            </Button>
            <Button size="sm" variant="primary" disabled={busy} onClick={() => act(() => call("resolveConfirm", block.cid, true))}>
              {t(L, "打开", "Open")}
            </Button>
          </div>
        </div>
      </div>
    );
  }
  if (state !== "pending") {
    return (
      <div className="tr-resolved-line">
        {cardMark(state)}
        <span>{state === "confirmed" ? t(L, "已允许", "Allowed") : state === "stopped" ? t(L, "已停止，未执行", "Stopped, not run")
          : state === "expired" ? t(L, "已失效，未执行", "Expired, not run") : t(L, "已拒绝", "Denied")}</span>
        <span className="tr-mono">{block.name}</span>
        {block.arg && <span className="tr-faint">· {block.arg}</span>}
      </div>
    );
  }
  return (
    <div className="tr-card tr-confirm">
      <div className="tr-card-head">
        <ShieldQuestion size={15} className="tr-warn" />
        <span className="tr-card-title">{t(L, "需要你的允许", "Permission needed")}</span>
      </div>
      <div className="tr-card-body">
        <div className="tr-confirm-what">
          <span className="tr-mono">{block.name}</span>
          {block.arg && <span className="tr-confirm-arg">{block.arg}</span>}
        </div>
        <div className="tr-card-actions">
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => call("resolveConfirm", block.cid, false))}>
            {t(L, "拒绝", "Deny")}
          </Button>
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => act(() => call("resolveConfirmSession", block.cid, block.name || ""))}>
            {t(L, "本会话始终允许", "Always allow this session")}
          </Button>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => act(() => call("resolveConfirm", block.cid, true))}>
            {t(L, "允许一次", "Allow once")}
          </Button>
        </div>
      </div>
    </div>
  );
});

/* ---------------- 澄清提问 ---------------- */

type Q = { id?: string; prompt?: string; question?: string; options?: { id: string; label: string }[]; allow_multiple?: boolean };

export const AskCard = memo(function AskCard({ block }: { block: Block }) {
  const L = useLang();
  const qs: Q[] = block.questions || [];
  const state = String(block.state || "pending");
  const [ans, setAns] = useState<Record<string, string | string[]>>({});
  const [free, setFree] = useState<Record<string, string>>({});
  const qidOf = (q: Q, i: number) => q.id || "q" + i;
  const pick = (q: Q, i: number, oid: string) => {
    const k = qidOf(q, i);
    setAns((a) => {
      if (q.allow_multiple) {
        const arr = Array.isArray(a[k]) ? [...(a[k] as string[])] : [];
        const j = arr.indexOf(oid);
        if (j >= 0) arr.splice(j, 1);
        else arr.push(oid);
        return { ...a, [k]: arr };
      }
      return { ...a, [k]: a[k] === oid ? "" : oid };
    });
    if (!q.allow_multiple) setFree((f) => ({ ...f, [k]: "" }));
  };
  const final = () => {
    const out: Record<string, string | string[]> = {};
    qs.forEach((q, i) => {
      const k = qidOf(q, i);
      const typed = (free[k] || "").trim();
      if (q.allow_multiple) {
        const arr = Array.isArray(ans[k]) ? [...(ans[k] as string[])] : [];
        if (typed) arr.push(typed);
        out[k] = arr;
      } else out[k] = typed || (ans[k] as string) || "";
    });
    return out;
  };
  const complete = () => {
    const f = final();
    return qs.every((q, i) => {
      const v = f[qidOf(q, i)];
      return Array.isArray(v) ? v.length > 0 : !!v;
    });
  };
  const submit = () => {
    if (!complete()) {
      pushToast(t(L, "请先完成所有问题", "Please answer every question"));
      return;
    }
    call("resolveQuestion", block.qid, JSON.stringify(final())).catch(() => undefined);
  };
  const answered = state !== "pending";
  return (
    <div className={cx("tr-card tr-ask", answered && "is-done")}>
      <div className="tr-card-head">
        <MessageCircleQuestion size={15} className="tr-accent" />
        <span className="tr-card-title">{t(L, "需要你的确认", "A few questions")}</span>
        {answered && (state === "stopped"
          ? <span className="tr-card-right tr-op-state"><Square size={10} />{t(L, "已停止", "Stopped")}</span>
          : state === "expired"
          ? <span className="tr-card-right tr-op-state"><Clock size={12} />{t(L, "已失效，没有收到回答", "Expired, no answer")}</span>
          : <span className="tr-card-right tr-op-state is-kept"><Check size={12} />{t(L, "已回答", "Answered")}</span>)}
      </div>
      {!answered && (
        <div className="tr-card-body">
          {qs.map((q, i) => {
            const k = qidOf(q, i);
            const cur = ans[k];
            return (
              <div key={k} className="tr-ask-q">
                <div className="tr-ask-prompt">
                  {q.prompt || q.question}
                  {q.allow_multiple && <span className="tr-faint"> {t(L, "（可多选）", "(select all that apply)")}</span>}
                </div>
                <div className="tr-ask-opts">
                  {(q.options || []).map((o) => {
                    const on = Array.isArray(cur) ? cur.includes(o.id) : cur === o.id;
                    return (
                      <button key={o.id} className={cx("tr-ask-opt", on && "is-on")} aria-pressed={on} onClick={() => pick(q, i, o.id)}>
                        {q.allow_multiple && <span className="tr-ask-box">{on && <Check size={11} />}</span>}
                        {o.label}
                      </button>
                    );
                  })}
                </div>
                <input className="tr-ask-free" value={free[k] || ""} placeholder={t(L, "或者输入你的回答…", "Or type your own answer…")}
                  onChange={(e) => {
                    const v = e.target.value;
                    setFree((f) => ({ ...f, [k]: v }));
                    if (!q.allow_multiple && v) setAns((a) => ({ ...a, [k]: "" }));
                  }}
                  onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && submit()} />
              </div>
            );
          })}
          <div className="tr-card-actions">
            <Button size="sm" variant="primary" onClick={submit}>{t(L, "提交", "Submit")}</Button>
          </div>
        </div>
      )}
    </div>
  );
});

/* ---------------- 上下文压缩 ---------------- */
// 与 Claude 一致：对话里一行状态，不是分隔线、不弹 toast。压缩中 → 已压缩会话 · 节省 N tokens / 压缩失败。
// 旧会话里存的块没有 state（只有 label），按"已压缩"显示。

function compactK(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1).replace(/\.0$/, "")}K` : String(n);
}

export const CompactionRow = memo(function CompactionRow({ block }: { block: Block }) {
  const L = useLang();
  const state = String(block.state || "done");
  const before = Number(block.before_tokens) || 0;
  const after = Number(block.after_tokens) || 0;
  let label: string;
  if (state === "running") label = t(L, "正在压缩…", "Compacting…");
  else if (state === "failed") label = t(L, "压缩失败", "Compaction failed");
  else if (before > after && after > 0) label = t(L, `已压缩会话 · 节省 ${compactK(before - after)} tokens`, `Compacted session · saved ${compactK(before - after)} tokens`);
  else if (before > 0) label = t(L, `已压缩会话 · 原 ${compactK(before)} tokens`, `Compacted session · from ${compactK(before)} tokens`);
  else if (block.label) label = t(L, `已压缩会话 · ${block.label}`, `Compacted session · ${block.label}`);
  else label = t(L, "已压缩会话", "Compacted session");
  const hint = state === "failed"
    ? (block.reason ? String(block.reason) : t(L, "没能腾出空间。再发一条消息重试，或新开会话。", "Couldn’t free up space. Send a message to try again, or start a new session."))
    : block.ineffective ? t(L, "自动压缩没起作用：可以再压缩一次，或新开会话。", "Compacting automatically didn’t help. Compact again, or start a new session.")
    : "";
  return (
    <div className={cx("tr-compaction", state === "failed" && "is-failed")} role="status">
      <div className="tr-compaction-line">
        <span className={cx("tr-compaction-label", state === "running" && "shimmer-text")}>{label}</span>
        {state === "running" ? <Spinner size={11} /> : state === "failed" ? <X size={12} /> : null}
      </div>
      {hint && <div className="tr-compaction-hint">{hint}</div>}
    </div>
  );
});

/* ---------------- 兜底 ---------------- */

export const FallbackBlock = memo(function FallbackBlock({ block }: { block: Block }) {
  const [open, setOpen] = useState(false);
  const text = typeof block.text === "string" ? block.text : typeof block.md === "string" ? block.md : "";
  if (text) return <Markdown text={text} />;
  return (
    <div className="tr-card tr-fallback">
      <div className="tr-card-head is-clickable" onClick={() => setOpen((o) => !o)} role="button">
        <span className="tr-card-sub tr-mono">{block.kind || "block"}</span>
        <ChevronRight size={14} className={cx("pr-chev", open && "is-open")} />
      </div>
      {open && <pre className="pr-detail">{JSON.stringify(block, null, 2)}</pre>}
    </div>
  );
});
