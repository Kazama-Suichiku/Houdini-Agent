// 用户消息（右侧气泡）与助手消息（无气泡正文 + 过程段 + 卡片 + 悬停操作条）。
import { PluginSuggestCard } from "../plugins/SuggestCard";
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { Copy, GitFork, History, Pencil, RotateCcw, StepForward, ThumbsDown, ThumbsUp } from "lucide-react";
import type { Block, Row } from "../../types";
import { call } from "../../bridge";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { BrandMark, Button, Dialog, IconButton, Tooltip, cx } from "../ui";
import { CodeBlock } from "../markdown/CodeBlock";
import { NodeHipContext, copyText, fileUrl } from "../markdown/links";
import { ProcessSection } from "./Process";
import {
  AskCard, CompactionRow, ConceptCard, ConfirmCard, FallbackBlock, ImageCard, VideoCard, MeshyCard,
  NodeOpCard, NodeOpGroupCard, ProseBlock, TodoCard,
} from "./cards";
import { PlanCard, PlanStreamCard } from "./Plan";
import { CommunityPublishCard } from "../community/PublishCard";
import { ThreadDraftCard } from "../community/ThreadDraftCard";
import { SteerBubble } from "./Steer";
import { openLightbox } from "./Lightbox";
import { absTime, fmtSecs, fmtTokens, relTime, sameJson, segmentBlocks } from "./util";

/* ---------------- 相对时间 ---------------- */

// 消息行是 memo 的，内容不变就不重渲染；「多久之前」走一个全局分钟时钟单独刷新，避免一直停在「刚刚」
const clockSubs = new Set<() => void>();
let clockNow = Date.now();
let clockTimer: number | undefined;
function subscribeClock(cb: () => void) {
  clockSubs.add(cb);
  if (clockTimer === undefined) {
    clockTimer = window.setInterval(() => {
      clockNow = Date.now();
      clockSubs.forEach((f) => f());
    }, 30_000);
  }
  return () => {
    clockSubs.delete(cb);
    if (!clockSubs.size && clockTimer !== undefined) {
      window.clearInterval(clockTimer);
      clockTimer = undefined;
    }
  };
}

function RelTime({ ts, lang }: { ts: number; lang: "zh" | "en" }) {
  const now = useSyncExternalStore(subscribeClock, () => clockNow);
  return <>{relTime(ts, lang, now)}</>;
}

/* ---------------- 用户消息 ---------------- */

export const UserMessage = memo(function UserMessage({ row, running }: { row: Row; running: boolean }) {
  const L = useLang();
  const p = row.payload || {};
  const text: string = String(p.text || "");
  const images: string[] = (p.images || []).map((x: any) => fileUrl(String(x))).filter(Boolean);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(text);
  const [expanded, setExpanded] = useState(false);
  const [askRewind, setAskRewind] = useState(false);
  const ta = useRef<HTMLTextAreaElement>(null);
  const long = text.length > 1200 || text.split("\n").length > 14;

  useLayoutEffect(() => {
    if (!editing || !ta.current) return;
    const el = ta.current;
    el.style.height = "auto";
    el.style.height = Math.min(320, el.scrollHeight + 2) + "px";
  }, [editing, draft]);
  useEffect(() => {
    if (editing && ta.current) {
      ta.current.focus();
      ta.current.setSelectionRange(draft.length, draft.length);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);

  const resend = () => {
    const v = draft.trim();
    if (!v) return;
    setEditing(false);
    call("editAndResend", row.index, v).catch(() => undefined);
  };

  return (
    <div className="msg-user">
      {images.length > 0 && (
        <div className="msg-user-images">
          {images.map((s, i) => (
            <img key={i} src={s} alt="" loading="lazy" decoding="async" data-lightbox="" onClick={() => openLightbox(images, i)} />
          ))}
        </div>
      )}
      {editing ? (
        <div className="msg-user-edit">
          <textarea ref={ta} value={draft} onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setEditing(false);
              else if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
                e.preventDefault();
                resend();
              }
            }} />
          <div className="msg-user-edit-foot">
            <span className="tr-faint">{t(L, "将从这条消息重新开始，之后的对话会被替换", "Restarts from here; later messages are replaced")}</span>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{t(L, "取消", "Cancel")}</Button>
            <Button size="sm" variant="primary" disabled={!draft.trim() || running} onClick={resend}>{t(L, "保存并重发", "Save & resend")}</Button>
          </div>
        </div>
      ) : text ? (
        <div className={cx("msg-user-bubble", long && !expanded && "is-clamped")}>
          {text}
          {long && (
            <button className="msg-user-more" onClick={() => setExpanded((x) => !x)}>
              {expanded ? t(L, "收起", "Show less") : t(L, "展开全部", "Show more")}
            </button>
          )}
        </div>
      ) : null}
      {!editing && (
        <div className="msg-actions is-user">
          {p.ts ? (
            <Tooltip label={absTime(p.ts, L)}><span className="msg-meta"><RelTime ts={p.ts} lang={L} /></span></Tooltip>
          ) : null}
          <IconButton size="sm" icon={<Copy />} label={t(L, "复制", "Copy")} onClick={() => call("copyMessageMarkdown", row.index).catch(() => copyText(text))} />
          <IconButton size="sm" icon={<Pencil />} label={t(L, "编辑并重发", "Edit & resend")} disabled={running}
            onClick={() => { setDraft(text); setEditing(true); }} />
          <IconButton size="sm" icon={<GitFork />} label={t(L, "从这里分叉新会话", "Fork from here")} disabled={running}
            onClick={() => call("forkFromRow", row.index).catch(() => undefined)} />
          <IconButton size="sm" icon={<History />} label={t(L, "回退到这条消息之前", "Rewind to before this message")} disabled={running}
            onClick={() => setAskRewind(true)} />
        </div>
      )}
      <Dialog open={askRewind} onClose={() => setAskRewind(false)} width={440}
        title={t(L, "回退到这条消息之前？", "Rewind to before this message?")}
        footer={<>
          <Button variant="ghost" onClick={() => setAskRewind(false)}>{t(L, "取消", "Cancel")}</Button>
          <Button variant="primary" onClick={() => { setAskRewind(false); call("rewindToRow", row.index, true).catch(() => undefined); }}>
            {t(L, "回退", "Rewind")}
          </Button>
        </>}>
        <p className="tr-dialog-text">
          {t(L, "这条消息及之后的对话会被移除，之后在 Houdini 中所做的节点操作也会被撤销。",
            "This message and everything after it will be removed, and node operations made since then will be undone in Houdini.")}
        </p>
      </Dialog>
    </div>
  );
}, (a, b) => a.running === b.running && a.row.index === b.row.index && sameJson(a.row.payload, b.row.payload));

/* ---------------- 助手消息 ---------------- */

function renderBlock(b: Block): ReactNode {
  switch (b?.kind) {
    case "prose": return <ProseBlock block={b} />;
    case "code": return <CodeBlock code={String(b.code || "")} lang={b.lang} />;
    case "todo": return <TodoCard block={b} />;
    case "nodeop": return <NodeOpCard block={b} />;
    case "nodeop_group": return <NodeOpGroupCard block={b} />;
    case "image": return <ImageCard block={b} />;
    case "video": return <VideoCard block={b} />;
    case "concept": return <ConceptCard block={b} />;
    case "meshy": return <MeshyCard block={b} />;
    case "confirm": return <ConfirmCard block={b} />;
    case "askq": return <AskCard block={b} />;
    case "community_publish": return <CommunityPublishCard block={b} />;
    case "community_thread": return <ThreadDraftCard block={b} />;
    case "plugin_suggest": return <PluginSuggestCard block={b} />;
    case "compaction": return <CompactionRow block={b} />;
    case "steer": return <SteerBubble block={b} />;
    // 旧会话里的插队记录：已被模型读到的（pos 0）照常显示为用户气泡，其余不显示
    case "queued": return Number(b.pos) === 0 ? <SteerBubble block={b} /> : null;
    case "planstream": return <PlanStreamCard block={b} />;
    default: return <FallbackBlock block={b || { kind: "unknown" }} />;
  }
}

/** 单个块：内容不变时不重渲染（Bridge 推送的是新对象） */
const BlockView = memo(function BlockView({ block }: { block: Block }) {
  return <>{renderBlock(block)}</>;
}, (a, b) => sameJson(a.block, b.block));

const ProcessView = memo(function ProcessView({ blocks, live }: { blocks: Block[]; live: boolean }) {
  return <ProcessSection blocks={blocks} live={live} />;
}, (a, b) => a.live === b.live && sameJson(a.blocks, b.blocks));

const CONTENT_KINDS = new Set(["prose", "code"]);

export const AiMessage = memo(function AiMessage({ row, live, running }: { row: Row; live: boolean; running: boolean }) {
  const L = useLang();
  const p = row.payload || {};
  const blocks = row.blocks || [];
  const segs = useMemo(() => segmentBlocks(blocks), [blocks]);
  const [rated, setRated] = useState<number>(Number(p.rated || 0));
  useEffect(() => setRated(Number(p.rated || 0)), [p.rated]);

  const meta: string[] = [];
  if (p.duration_s > 0) meta.push(fmtSecs(Number(p.duration_s), L));
  if (p.tool_calls > 0) meta.push(t(L, `${p.tool_calls} 次工具调用`, `${p.tool_calls} tool calls`));
  if (p.turn_tokens > 0) meta.push(`${fmtTokens(p.turn_tokens)} tokens`);

  const rate = (v: 1 | -1) => {
    setRated(v);
    call("rateMessage", row.index, v === 1).catch(() => undefined);
  };

  if (!segs.length && !live) return null;
  // 手动压缩单独占一行：只有压缩状态，没有回复操作（评价 / 复制 / 重新生成）
  const markerOnly = blocks.length > 0 && blocks.every((b) => b?.kind === "compaction");
  return (
    <NodeHipContext.Provider value={String(p.hip || "")}>
    <div className={cx("msg-ai", live && "is-live")}>
      {segs.map((s, i) => {
        if (s.type === "process") {
          const segLive = live && !segs.slice(i + 1).some((x) => x.type === "process" || (x.type === "block" && CONTENT_KINDS.has(x.block?.kind)));
          return <div key={s.key} className="msg-seg is-process"><ProcessView blocks={s.blocks} live={segLive} /></div>;
        }
        return <div key={s.key} className={cx("msg-seg", `is-${s.block?.kind || "unknown"}`)}><BlockView block={s.block} /></div>;
      })}
      {live && <div className="msg-live-mark"><BrandMark size={20} animate /></div>}
      {!live && segs.length > 0 && !markerOnly && (
        <div className={cx("msg-actions is-ai", rated !== 0 && "has-rating")}>
          <IconButton size="sm" icon={<ThumbsUp />} label={t(L, "好回答", "Good response")} active={rated === 1}
            className={cx(rated === 1 && "is-rated")} onClick={() => rate(1)} />
          <IconButton size="sm" icon={<ThumbsDown />} label={t(L, "不好", "Bad response")} active={rated === -1}
            className={cx(rated === -1 && "is-rated")} onClick={() => rate(-1)} />
          <IconButton size="sm" icon={<Copy />} label={t(L, "复制为 Markdown", "Copy as Markdown")}
            onClick={() => call("copyMessageMarkdown", row.index).catch(() => undefined)} />
          <IconButton size="sm" icon={<RotateCcw />} label={t(L, "重新生成", "Regenerate")} disabled={running}
            onClick={() => call("regenerateFromRow", row.index).catch(() => undefined)} />
          <IconButton size="sm" icon={<StepForward />} label={t(L, "继续生成", "Continue")} disabled={running}
            onClick={() => call("continueResponse").catch(() => undefined)} />
          <IconButton size="sm" icon={<GitFork />} label={t(L, "从这里分叉新会话", "Fork from here")} disabled={running}
            onClick={() => call("forkFromRow", row.index).catch(() => undefined)} />
          {/* 对齐 Claude：操作条上显示「多久之前」；完整时间与本轮统计放在悬停提示里 */}
          {(p.done_ts || p.ts) ? (
            <Tooltip label={[absTime(p.done_ts || p.ts, L), ...meta].join(" · ")}>
              <span className="msg-meta"><RelTime ts={p.done_ts || p.ts} lang={L} /></span>
            </Tooltip>
          ) : meta.length > 0 && <span className="msg-meta">{meta.join(" · ")}</span>}
        </div>
      )}
    </div>
    </NodeHipContext.Provider>
  );
}, (a, b) => a.live === b.live && a.running === b.running && a.row.index === b.row.index
  && sameJson(a.row.payload, b.row.payload) && (a.row.blocks === b.row.blocks || sameJson(a.row.blocks, b.row.blocks)));

export const PlanRow = memo(function PlanRow({ row }: { row: Row }) {
  return <PlanCard plan={row.payload || {}} />;
}, (a, b) => sameJson(a.row.payload, b.row.payload));

/** 未知行类型：中性兜底 */
export function UnknownRow({ row }: { row: Row }) {
  const text = String(row.payload?.text || "");
  return text ? <div className="msg-unknown">{text}</div> : null;
}

/** 供 Transcript 使用 */
export function useRunning() {
  return !!useCtl<boolean>("running");
}
