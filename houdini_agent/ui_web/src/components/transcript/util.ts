import type { Block } from "../../types";

/** 浅比较之外的内容比较：Bridge 每次推送都是新对象，用 JSON 判等避免无谓重渲染 */
export function sameJson(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  try {
    return JSON.stringify(a) === JSON.stringify(b);
  } catch {
    return false;
  }
}

export function relTime(ts: number, lang: "zh" | "en", nowMs: number = Date.now()): string {
  if (!ts) return "";
  const diff = Math.max(0, Math.max(nowMs, Date.now()) / 1000 - ts);
  if (diff < 60) return lang === "en" ? "just now" : "刚刚";
  if (diff < 3600) return lang === "en" ? `${Math.round(diff / 60)}m ago` : `${Math.round(diff / 60)} 分钟前`;
  if (diff < 86400) return lang === "en" ? `${Math.round(diff / 3600)}h ago` : `${Math.round(diff / 3600)} 小时前`;
  const d = new Date(ts * 1000);
  const days = Math.round(diff / 86400);
  if (days < 7) return lang === "en" ? `${days}d ago` : `${days} 天前`;
  return d.toLocaleDateString(lang === "en" ? "en-US" : "zh-CN", { month: "short", day: "numeric" });
}

export function absTime(ts: number, lang: "zh" | "en"): string {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString(lang === "en" ? "en-US" : "zh-CN", {
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

/** "2.1s" / "573.0s" / "1m 3s" / "…" → 秒；无法解析返回 0 */
export function parseSecs(v: unknown): number {
  if (typeof v === "number") return v;
  const s = String(v || "").trim();
  if (!s || s.includes("…")) return 0;
  let total = 0;
  const m = s.match(/([\d.]+)\s*(ms|h|m|s)?/g);
  if (!m) return 0;
  for (const part of m) {
    const mm = /([\d.]+)\s*(ms|h|m|s)?/.exec(part)!;
    const n = parseFloat(mm[1]);
    const unit = mm[2] || "s";
    total += unit === "ms" ? n / 1000 : unit === "h" ? n * 3600 : unit === "m" ? n * 60 : n;
  }
  return total;
}

export function fmtSecs(sec: number, lang: "zh" | "en"): string {
  if (sec < 1) return lang === "en" ? "<1s" : "不到 1 秒";
  if (sec < 60) return lang === "en" ? `${Math.round(sec)}s` : `${Math.round(sec)} 秒`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return lang === "en" ? `${m}m ${s}s` : `${m} 分 ${s} 秒`;
}

export function fmtTokens(n: number): string {
  if (n >= 1000) return (n / 1000).toFixed(1) + "k";
  return String(n);
}

export const PROCESS_KINDS = new Set(["thinking", "thinking_group", "exec", "shell"]);

export type Seg =
  | { type: "process"; key: string; blocks: Block[]; last: boolean }
  | { type: "block"; key: string; block: Block; last: boolean };

/** 把一条回复的 blocks 切成段：连续的思考 / 工具块合并成一个"过程"段 */
export function segmentBlocks(blocks: Block[]): Seg[] {
  const segs: Seg[] = [];
  let run: Block[] | null = null;
  let runStart = 0;
  blocks.forEach((b, i) => {
    if (b && PROCESS_KINDS.has(b.kind)) {
      if (!run) {
        run = [];
        runStart = i;
      }
      run.push(b);
    } else {
      if (run) segs.push({ type: "process", key: "p" + runStart, blocks: run, last: false });
      run = null;
      segs.push({ type: "block", key: "b" + i, block: b, last: false });
    }
  });
  if (run) segs.push({ type: "process", key: "p" + runStart, blocks: run, last: false });
  if (segs.length) segs[segs.length - 1].last = true;
  return segs;
}
