// 上下文用量：小圆环 + 弹层（上下文构成分项、距自动压缩、压缩 / Token 分析入口）。
// 数据来自 tokenStats()；ctxText / tokenText 变化时重新读取。
import { useState } from "react";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Button, Popover, Tooltip, cx } from "../ui";
import { act, openDialog, useQuery } from "../sidebar/rpc";
import "./header.css";

export interface TokenStats {
  ctx_used?: number; ctx_limit?: number; ctx_pct?: number; ctx_actual?: number; has_breakdown?: boolean;
  bd_messages?: number; bd_system?: number; bd_systools?: number; bd_mcp?: number; bd_plugin?: number; bd_skills?: number; bd_memory?: number;
  bd_buffer?: number; bd_free?: number; bd_systools_n?: number; bd_mcp_n?: number; bd_plugin_n?: number; bd_plugin_avail?: number; bd_skills_n?: number; bd_memory_n?: number;
  until_compact?: number; total?: number; requests?: number; cache_hit_rate?: number; model?: string;
}

export function fmtK(n: number | undefined): string {
  const v = Number(n) || 0;
  if (v >= 1e6) return (v / 1e6).toFixed(v >= 1e7 ? 1 : 2).replace(/\.0+$/, "") + "M";
  if (v >= 1000) return (v / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  return String(Math.round(v));
}

/** 共享读取：组件挂载期间随 ctxText / tokenText / sessionsChanged 刷新 */
export function useTokenStats(enabled = true): TokenStats {
  const ctxText = useCtl<string>("ctxText");
  const tokenText = useCtl<string>("tokenText");
  const model = useCtl<string>("model");
  const [st] = useQuery<TokenStats>("tokenStats", [], {
    initial: {}, enabled, deps: [ctxText, tokenText, model], signals: ["sessionsChanged"],
    map: (r) => (r && typeof r === "object" ? r : {}),
  });
  return st;
}

export function Ring({ pct, size = 18, stroke = 2.4 }: { pct: number; size?: number; stroke?: number }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const p = Math.max(0, Math.min(1, pct || 0));
  const tone = p > 0.85 ? "var(--danger)" : p > 0.65 ? "var(--warn)" : "var(--text-muted)";
  return (
    <svg className="ctx-ring" width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--border-strong)" strokeWidth={stroke} />
      {p > 0.004 && (
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={tone} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={`${c * p} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      )}
    </svg>
  );
}

const SEGMENTS: { key: keyof TokenStats; zh: string; en: string; color: string }[] = [
  { key: "bd_messages", zh: "消息", en: "Messages", color: "var(--info)" },
  { key: "bd_system", zh: "系统提示词", en: "System prompt", color: "var(--ok)" },
  { key: "bd_systools", zh: "系统工具", en: "System tools", color: "var(--accent)" },
  { key: "bd_mcp", zh: "MCP 工具", en: "MCP tools", color: "color-mix(in srgb, var(--accent) 50%, var(--text))" },
  { key: "bd_plugin", zh: "插件工具", en: "Plugin tools", color: "color-mix(in srgb, var(--ok) 45%, var(--accent))" },
  { key: "bd_skills", zh: "Skills", en: "Skills", color: "var(--warn)" },
  { key: "bd_memory", zh: "记忆文件", en: "Memory files", color: "color-mix(in srgb, var(--info) 55%, var(--text))" },
  { key: "bd_buffer", zh: "自动压缩缓冲", en: "Autocompact buffer", color: "var(--text-faint)" },
  { key: "bd_free", zh: "可用空间", en: "Free space", color: "var(--border-strong)" },
];

export function ContextBreakdown({ st, onClose }: { st: TokenStats; onClose: () => void }) {
  const lang = useLang();
  const limit = Math.max(1, Number(st.ctx_limit) || 1);
  const used = Number(st.ctx_used) || 0;
  const pct = (v: number) => {
    const p = (v / limit) * 100;
    return p > 0 && p < 0.1 ? "<0.1%" : p.toFixed(1).replace(/\.0$/, "") + "%";
  };
  const counts: [string, number][] = [
    [t(lang, "系统工具", "System tools"), st.bd_systools_n || 0],
    [t(lang, "MCP 工具", "MCP tools"), st.bd_mcp_n || 0],
    [t(lang, "插件工具", "Plugin tools"), st.bd_plugin_n || 0],
    ["Skills", st.bd_skills_n || 0],
    [t(lang, "记忆文件", "Memory files"), st.bd_memory_n || 0],
  ];
  return (
    <div className="ctx-pop">
      <div className="ctx-pop-head">
        <span className="ctx-pop-title">{t(lang, "上下文窗口", "Context window")}</span>
        <span className="ctx-pop-num">{fmtK(used)} / {fmtK(limit)} <span className="ctx-pop-pct">({pct(used)})</span></span>
      </div>
      {!!st.ctx_actual && (
        <div className="ctx-pop-sub">{t(lang, "最近请求实际", "Last request actual")} {fmtK(st.ctx_actual)}</div>
      )}
      {st.has_breakdown ? (
        <>
          <div className="ctx-bar">
            {SEGMENTS.map((s) => {
              const v = Number(st[s.key]) || 0;
              if (v <= 0) return null;
              return <span key={s.key} style={{ width: `${(v / limit) * 100}%`, background: s.color }} />;
            })}
          </div>
          <div className="ctx-legend">
            {SEGMENTS.map((s) => {
              const v = Number(st[s.key]) || 0;
              return (
                <div key={s.key} className={cx("ctx-legend-row", v <= 0 && "is-zero")}>
                  <span className="ctx-dot" style={{ background: s.color }} />
                  <span className="ctx-legend-k">{t(lang, s.zh, s.en)}</span>
                  <span className="ctx-legend-v">{fmtK(v)}</span>
                  <span className="ctx-legend-p">{pct(v)}</span>
                </div>
              );
            })}
          </div>
          <div className="ctx-counts">
            {counts.map(([k, v]) => (
              <span key={k}><b>{v}</b> {k}</span>
            ))}
          </div>
        </>
      ) : (
        <div className="ctx-pop-empty">{t(lang, "开始对话后显示上下文构成", "Breakdown appears once the chat starts")}</div>
      )}
      <div className="ctx-pop-foot">
        <span className="ctx-pop-compact">
          {fmtK(Number(st.until_compact) || 0)} {t(lang, "后自动压缩", "until auto-compact")}
        </span>
        <div className="ctx-pop-btns">
          <Button size="sm" variant="ghost" onClick={() => { onClose(); openDialog("token"); }}>
            {t(lang, "Token 分析", "Token analytics")}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => { onClose(); act("menuAction", "optimize"); }}>
            {t(lang, "压缩会话", "Compact")}
          </Button>
        </div>
      </div>
    </div>
  );
}

/** 顶栏 / 输入框用的上下文指示器（圆环 + 可选百分比，点开构成弹层） */
export function ContextIndicator({ showText = true, placement = "bottom-end" }: {
  showText?: boolean; placement?: "bottom-end" | "top-end";
}) {
  const lang = useLang();
  const ctxText = useCtl<string>("ctxText") || "";
  const tokenText = useCtl<string>("tokenText") || "";
  const st = useTokenStats();
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const pct = Number(st.ctx_pct) || 0;
  return (
    <>
      <Tooltip label={`${ctxText} ${t(lang, "上下文", "context")} · ${tokenText}`} side={placement.startsWith("top") ? "top" : "bottom"}>
        <button className={cx("ctx-btn", open && "is-open")} onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); }}
          aria-label={t(lang, "上下文用量", "Context usage")}>
          <Ring pct={pct} />
          {showText && <span className="ctx-btn-text">{Math.round(pct * 100)}%</span>}
        </button>
      </Tooltip>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement={placement} className="ctx-popover">
        <ContextBreakdown st={st} onClose={() => setOpen(false)} />
      </Popover>
    </>
  );
}
