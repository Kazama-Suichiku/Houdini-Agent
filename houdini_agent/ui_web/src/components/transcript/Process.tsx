// 思考 + 工具调用的"过程"段（Claude Code 桌面端式）：一行摘要标题 + 可展开的竖向时间线。
import { memo, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, BookOpen, Box, Brain, Camera, Check, ChevronRight, FileText, Globe, Image as ImageIcon,
  Link2, ListChecks, Network, Search, Settings2, Sparkles, SquareTerminal, Trash2, Wrench, X,
} from "lucide-react";
import type { Block } from "../../types";
import { t, useLang } from "../../hooks";
import { Spinner, cx } from "../ui";
import { Markdown } from "../markdown/Markdown";
import { highlight } from "../markdown/highlight";
import { fmtSecs, parseSecs } from "./util";

type ThinkStep = { kind: "think"; text: string; preview: string; secs: number; open: boolean };
type Diff = { path: string; text: string };
type ToolStep = { kind: "tool"; name: string; arg: string; time: string; state: string; detail: string; t0: number; progress: string; diff: Diff | null };
type ShellStep = { kind: "shell"; py: boolean; code: string; out: string; success: boolean };
type Step = ThinkStep | ToolStep | ShellStep;

function collect(blocks: Block[]): Step[] {
  const out: Step[] = [];
  const think = (text: string, preview: string, dur: unknown): ThinkStep => {
    const d = String(dur ?? "");
    return { kind: "think", text: text || "", preview: preview || "", secs: parseSecs(d), open: d.includes("…") || d === "" };
  };
  for (const b of blocks) {
    if (!b) continue;
    if (b.kind === "thinking") out.push(think(b.text || "", "", b.dur));
    else if (b.kind === "thinking_group") {
      for (const s of b.steps || []) out.push(think(s.text || "", s.preview || "", s.dur));
    } else if (b.kind === "exec") {
      // execute_python / execute_shell 的代码与输出（shells）放回它自己那一行的位置，
      // 而不是整组工具之后再补一张卡——否则同一轮里后调用的工具会排到它前面，且同一调用出现两次。
      const shells = (b.shells || []).filter(Boolean);
      const used = new Set<number>();
      const shellStep = (s: any): ShellStep => ({ kind: "shell", py: s.shellKind === "execute_python", code: String(s.code || ""), out: String((s.error && String(s.error).length ? s.error : s.output) || ""), success: s.success !== false });
      for (const r of b.tools || []) {
        if (!r) continue;
        if (r.state === "think") {
          out.push(think(r.detail || "", r.arg || "", r.time));
          continue;
        }
        if (r.state !== "run" && (r.name === "execute_python" || r.name === "execute_shell")) {
          const j = shells.findIndex((s: any, i: number) => !used.has(i) && s.shellKind === r.name);
          if (j >= 0) {
            used.add(j);
            out.push(shellStep(shells[j]));
            continue;
          }
        }
        out.push({ kind: "tool", name: String(r.name || ""), arg: String(r.arg || ""), time: String(r.time || ""), state: String(r.state || "ok"), detail: String(r.detail || ""), t0: Number(r.t0) || 0, progress: String(r.progress || ""), diff: r.diff && r.diff.text ? { path: String(r.diff.path || ""), text: String(r.diff.text) } : null });
      }
      shells.forEach((s: any, i: number) => { if (!used.has(i)) out.push(shellStep(s)); });
    } else if (b.kind === "shell") {
      out.push({ kind: "shell", py: b.shellKind === "execute_python", code: String(b.code || ""), out: String((b.error && String(b.error).length ? b.error : b.output) || ""), success: b.success !== false });
    }
  }
  return out;
}

/** 工具名 → 图标（按工具家族粗分） */
function toolIcon(name: string) {
  const n = name.toLowerCase();
  if (n === "思考") return Brain;
  if (/python|shell|exec|hscript|run_command|terminal/.test(n)) return SquareTerminal;
  if (/screenshot|capture|viewport|render|snapshot/.test(n)) return Camera;
  if (/meshy|image|concept|generate/.test(n)) return /image/.test(n) ? ImageIcon : Sparkles;
  if (/skill|doc|help|manual/.test(n)) return BookOpen;
  if (/web|http|fetch|url|browse/.test(n)) return Globe;
  if (/delete|remove/.test(n)) return Trash2;
  if (/connect|wire|link/.test(n)) return Link2;
  if (/todo|plan|task/.test(n)) return ListChecks;
  if (/network|structure|graph|children/.test(n)) return Network;
  if (/get_|list|search|find|read|inspect|query|check|verify|info/.test(n)) return Search;
  if (/param|set_|setting|config/.test(n)) return Settings2;
  if (/create|node|copy|build|wrangle/.test(n)) return Box;
  if (/file|save|load|write|export|import/.test(n)) return FileText;
  return Wrench;
}

const ThinkRow = memo(function ThinkRow({ step, active }: { step: ThinkStep; active: boolean }) {
  const L = useLang();
  const [more, setMore] = useState(false);
  const body = step.text.trim();
  const long = body.length > 420 || body.split("\n").length > 7;
  // 正在流式输出：只显示最新几行并贴底滚动（像 Claude 一样看到正在写的内容），写完再按开头折叠
  const streaming = active && step.open;
  const tailRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = tailRef.current;
    if (streaming && el) el.scrollTop = el.scrollHeight;
  }, [streaming, body]);
  return (
    <div className={cx("pr-step pr-think", active && "is-active")}>
      <span className="pr-dot"><Brain size={13} /></span>
      <div className="pr-think-body">
        {body ? (
          <div ref={tailRef} className={cx("pr-think-text", streaming && long && "is-tail", !streaming && long && !more && "is-clamped")}>
            <Markdown text={body} variant="compact" />
          </div>
        ) : (
          <div className={cx("pr-think-text", active && "shimmer-text")}>{step.preview || t(L, "思考中…", "Thinking…")}</div>
        )}
        {long && !streaming && (
          <button className="pr-more" onClick={() => setMore((m) => !m)}>
            {more ? t(L, "收起", "Show less") : t(L, "展开全部", "Show more")}
          </button>
        )}
      </div>
    </div>
  );
});

/** 运行中的工具行显示已运行时长（3 秒后出现）：长任务一眼能看出在跑，不是卡住。
 *  从后端记下的开始时刻（秒）算起，所以收起再展开、切换对话都不会从零重新计。 */
function Elapsed({ since }: { since: number }) {
  const L = useLang();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  if (!since) return null;              // 模型还在写参数，尚未开始执行
  const sec = now / 1000 - since;
  return sec >= 3 ? <span className="pr-tool-time">{fmtSecs(sec, L)}</span> : null;
}

/** 文件 / 节点代码改动（textdiff.unified 的格式：「@@ 旧行,新行」分块，行首 空格/-/+） */
function diffStats(text: string) {
  let add = 0, del = 0;
  for (const l of text.split("\n")) {
    if (l.startsWith("+")) add++;
    else if (l.startsWith("-")) del++;
  }
  return { add, del };
}

function DiffView({ diff }: { diff: Diff }) {
  const rows: { cls: string; no: string; mark: string; text: string }[] = [];
  let a = 0, b = 0;
  for (const l of diff.text.split("\n")) {
    if (l.startsWith("@@")) {
      const m = /^@@ (\d+),(\d+)/.exec(l);
      if (m) {
        if (rows.length) rows.push({ cls: "is-gap", no: "", mark: "", text: "⋯" });
        a = Number(m[1]); b = Number(m[2]);
      } else rows.push({ cls: "is-gap", no: "", mark: "", text: l.slice(3) });
      continue;
    }
    const tag = l.charAt(0), body = l.slice(1);
    if (tag === "+") rows.push({ cls: "is-add", no: String(b++), mark: "+", text: body });
    else if (tag === "-") rows.push({ cls: "is-del", no: String(a++), mark: "−", text: body });
    else { rows.push({ cls: "", no: String(b), mark: "", text: body }); a++; b++; }
  }
  return (
    <div className="pr-diff">
      <div className="pr-diff-path">{diff.path}</div>
      <div className="pr-diff-body">
        {rows.map((r, i) => (
          <div key={i} className={cx("pr-diff-line", r.cls)}>
            <span className="pr-diff-no">{r.no}</span>
            <span className="pr-diff-mark">{r.mark}</span>
            <span className="pr-diff-text">{r.text || " "}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

const ToolRow = memo(function ToolRow({ step, active, live }: { step: ToolStep; active: boolean; live: boolean }) {
  const L = useLang();
  const [open, setOpen] = useState(false);
  const Icon = toolIcon(step.name);
  const has = step.detail.trim().length > 0 || !!step.diff;
  const ds = step.diff ? diffStats(step.diff.text) : null;
  const running = step.state === "run" && live;
  // 被停止：执行中被打断，或回复已结束但工具没回结果
  const stale = step.state === "stopped" || (step.state === "run" && !live);
  const warn = step.state === "warn";
  const failed = step.state === "error" || step.state === "fail";
  return (
    <div className={cx("pr-step pr-tool", active && "is-active", open && "is-open")}>
      <span className={cx("pr-dot", warn && "is-warn", failed && "is-err")}><Icon size={13} /></span>
      <div className="pr-tool-main">
        <button className={cx("pr-tool-line", has && "is-clickable")} disabled={!has} onClick={() => setOpen((o) => !o)}
          aria-expanded={has ? open : undefined}>
          <span className={cx("pr-tool-name", running && "shimmer-text")}>{step.name}</span>
          {step.arg && <span className="pr-tool-arg">{step.arg}</span>}
          <span className="pr-tool-meta">
            {ds && <span className="pr-diff-stat"><b className="is-add">+{ds.add}</b><b className="is-del">−{ds.del}</b></span>}
            {running ? <Elapsed since={step.t0} /> : step.time && <span className="pr-tool-time">{step.time}</span>}
            {running ? <Spinner size={11} /> : warn ? (
              <span className="pr-warn" title={t(L, "有警告", "Warning")}><AlertTriangle size={12} /></span>
            ) : failed ? <span className="pr-err"><X size={12} /></span> : stale ? (
              <span className="pr-stale">{t(L, "已停止", "Stopped")}</span>
            ) : <Check size={12} className="pr-ok" />}
            {has && <ChevronRight size={13} className={cx("pr-chev", open && "is-open")} />}
          </span>
        </button>
        {running && step.progress && <div className="pr-tool-progress">{step.progress}</div>}
        {open && step.detail.trim() && <pre className={cx("pr-detail", warn && "is-warn")}>{step.detail}</pre>}
        {open && step.diff && <DiffView diff={step.diff} />}
      </div>
    </div>
  );
});

const ShellRow = memo(function ShellRow({ step }: { step: ShellStep }) {
  const L = useLang();
  const [open, setOpen] = useState(false);
  const lines = step.out ? step.out.split("\n").length : 0;
  return (
    <div className={cx("pr-step pr-tool", open && "is-open")}>
      <span className={cx("pr-dot", !step.success && "is-err")}><SquareTerminal size={13} /></span>
      <div className="pr-tool-main">
        <button className="pr-tool-line is-clickable" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <span className="pr-tool-name">{step.py ? "Python shell" : "System shell"}</span>
          <span className="pr-tool-arg">{step.code.split("\n").find((l) => l.trim()) || ""}</span>
          <span className="pr-tool-meta">
            {lines > 0 && <span className="pr-tool-time">{lines} {t(L, "行输出", lines === 1 ? "line" : "lines")}</span>}
            {step.success ? <Check size={12} className="pr-ok" /> : <span className="pr-err"><X size={12} /></span>}
            <ChevronRight size={13} className={cx("pr-chev", open && "is-open")} />
          </span>
        </button>
        {open && (
          <div className="pr-shell">
            <pre className="pr-shell-code"><code className="hljs" dangerouslySetInnerHTML={{ __html: highlight(step.code, step.py ? "python" : "bash") }} /></pre>
            {step.out && <pre className={cx("pr-shell-out", !step.success && "is-err")}>{step.out}</pre>}
          </div>
        )}
      </div>
    </div>
  );
});

/** 一段连续的思考 / 工具块 */
export const ProcessSection = memo(function ProcessSection({ blocks, live }: { blocks: Block[]; live: boolean }) {
  const L = useLang();
  const all = useMemo(() => collect(blocks), [blocks]);
  const steps = all;
  const [override, setOverride] = useState<boolean | null>(null);

  const tools = all.filter((s): s is ToolStep => s.kind === "tool");
  const nTools = tools.length + all.filter((s) => s.kind === "shell").length;
  const thinkSecs = all.reduce((a, s) => a + (s.kind === "think" ? s.secs : 0), 0);
  const nThink = all.filter((s) => s.kind === "think").length;
  const warns = tools.filter((s) => s.state === "warn").length;
  const anyRun = tools.some((s) => s.state === "run");
  const lastStep = steps[steps.length - 1];
  const thinkingNow = live && lastStep?.kind === "think" && (lastStep as ThinkStep).open;
  const active = live && (anyRun || thinkingNow);

  if (!steps.length) return null;
  const open = override ?? active;

  // 标题
  let title: string;
  let shimmer = false;
  if (active) {
    shimmer = true;
    const cur = [...steps].reverse().find((s) => (s.kind === "tool" && s.state === "run") || (s.kind === "think" && s.open)) || lastStep;
    if (cur.kind === "think") title = t(L, "思考中", "Thinking") + (cur.preview ? " · " + cur.preview : "…");
    else if (cur.kind === "tool") title = t(L, "正在运行 ", "Running ") + cur.name + (cur.arg ? " · " + cur.arg : "");
    else title = t(L, "正在执行脚本…", "Running script…");
  } else {
    const parts: string[] = [];
    if (nThink) parts.push(thinkSecs > 0 ? t(L, "思考 ", "Thought for ") + fmtSecs(thinkSecs, L) : t(L, "思考过程", "Thinking"));
    if (nTools) parts.push(t(L, `运行 ${nTools} 个工具`, `ran ${nTools} tool${nTools > 1 ? "s" : ""}`));
    if (!parts.length) parts.push(t(L, "运行脚本", "Ran scripts"));
    title = parts.join(" · ");
    if (L === "en") title = title.charAt(0).toUpperCase() + title.slice(1);
  }
  const activeIdx = active ? steps.length - 1 : -1;

  return (
    <div className={cx("pr", open && "is-open", active && "is-live")}>
      <button className="pr-head" onClick={() => setOverride(!open)} aria-expanded={open}>
        {active && <span className="pr-live-dot" />}
        <span className={cx("pr-head-title", shimmer && "shimmer-text")}>{title}</span>
        {!active && warns > 0 && (
          <span className="pr-head-warn"><AlertTriangle size={12} />{t(L, `${warns} 个警告`, `${warns} warning${warns > 1 ? "s" : ""}`)}</span>
        )}
        <ChevronRight size={14} className={cx("pr-chev", open && "is-open")} />
      </button>
      {open && (
        <div className="pr-timeline">
          {steps.map((s, i) =>
            s.kind === "think" ? <ThinkRow key={i} step={s} active={i === activeIdx} /> :
            s.kind === "tool" ? <ToolRow key={i} step={s} live={live} active={i === activeIdx || (live && s.state === "run")} /> :
            <ShellRow key={i} step={s} />)}
        </div>
      )}
    </div>
  );
});
