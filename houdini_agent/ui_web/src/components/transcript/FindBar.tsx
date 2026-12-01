// 会话内查找：Ctrl+F（焦点不在其他输入框时）或本地事件 ui:toggle-find 打开。
// 在已渲染的对话文本里查找（不区分大小写），用 CSS Custom Highlight 高亮，不改动 DOM。
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { ChevronDown, ChevronUp, Search, X } from "lucide-react";
import { emitLocal, onEvent } from "../../bridge";
import { t, useLang } from "../../hooks";
import { IconButton } from "../ui";

const HL_ALL = "tr-find";
const HL_CUR = "tr-find-current";
const hasHighlights = typeof CSS !== "undefined" && "highlights" in CSS && typeof (window as any).Highlight === "function";

function clearHighlights() {
  if (!hasHighlights) return;
  CSS.highlights.delete(HL_ALL);
  CSS.highlights.delete(HL_CUR);
}

function collect(root: HTMLElement, q: string): Range[] {
  const out: Range[] = [];
  if (!q) return out;
  const needle = q.toLocaleLowerCase();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(n) {
      const p = n.parentElement;
      if (!p || !n.nodeValue || !n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
      // 跳过操作条、按钮、KaTeX 的 MathML 副本等不可见/非正文文本
      if (p.closest(".msg-actions, .katex-mathml, button.md-code-btn, textarea, input, style, script")) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let node: Node | null;
  while ((node = walker.nextNode()) && out.length < 2000) {
    const text = (node.nodeValue || "").toLocaleLowerCase();
    let i = text.indexOf(needle);
    while (i >= 0 && out.length < 2000) {
      const r = document.createRange();
      r.setStart(node, i);
      r.setEnd(node, i + needle.length);
      out.push(r);
      i = text.indexOf(needle, i + needle.length);
    }
  }
  return out;
}

export function FindBar({ root, scroller, onNavigate }: {
  root: RefObject<HTMLDivElement | null>; scroller: RefObject<HTMLDivElement | null>; onNavigate: () => void;
}) {
  const L = useLang();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [count, setCount] = useState(0);
  const [cur, setCur] = useState(0);
  const ranges = useRef<Range[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const curRef = useRef(0);
  curRef.current = cur;

  const show = useCallback(() => {
    setOpen(true);
    requestAnimationFrame(() => {
      input.current?.focus();
      input.current?.select();
    });
  }, []);
  const close = useCallback(() => {
    setOpen(false);
    clearHighlights();
    ranges.current = [];
    setCount(0);
  }, []);

  // 打开方式：本地事件 / Ctrl+F
  useEffect(() => onEvent((ev) => {
    if (ev.kind === "ui:toggle-find") {
      if (open) close();
      else show();
    }
  }), [open, show, close]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "f")) return;
      const a = document.activeElement as HTMLElement | null;
      const inField = !!a && (a.tagName === "INPUT" || a.tagName === "TEXTAREA" || a.isContentEditable);
      const inTranscript = !!a && !!scroller.current?.contains(a);
      if (inField && !inTranscript && a !== input.current) return;
      e.preventDefault();
      show();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [show, scroller]);

  const paint = useCallback((idx: number, scroll: boolean) => {
    const rs = ranges.current;
    if (!hasHighlights) return;
    if (!rs.length) {
      clearHighlights();
      return;
    }
    const all = new Highlight(...rs);
    CSS.highlights.set(HL_ALL, all);
    const r = rs[Math.max(0, Math.min(idx, rs.length - 1))];
    CSS.highlights.set(HL_CUR, new Highlight(r));
    if (scroll) {
      const el = r.startContainer.parentElement;
      const rowEl = el?.closest<HTMLElement>("[data-row]");
      // 通知其他区域当前命中所在行（Transcript 自己收到 source=find 时不再二次滚动）
      if (rowEl) emitLocal("ui:scroll-to-row", { row: Number(rowEl.dataset.row), source: "find" });
      const sc = scroller.current;
      if (el && sc) {
        onNavigate();
        const rect = r.getBoundingClientRect();
        const box = sc.getBoundingClientRect();
        if (rect.height === 0 && rect.width === 0) el.scrollIntoView({ block: "center" });
        else if (rect.top < box.top + 40 || rect.bottom > box.bottom - 40) {
          sc.scrollTop += rect.top - box.top - box.height / 2;
        }
      }
    }
  }, [scroller, onNavigate]);

  const recompute = useCallback((keepPos: boolean) => {
    const el = root.current;
    ranges.current = el && q ? collect(el, q) : [];
    const n = ranges.current.length;
    setCount(n);
    const idx = keepPos ? Math.min(curRef.current, Math.max(0, n - 1)) : 0;
    setCur(idx);
    paint(idx, !keepPos);
  }, [root, q, paint]);

  // 查询变化 → 重新查找并跳到第一个
  useEffect(() => {
    if (!open) return;
    const id = window.setTimeout(() => recompute(false), 120);
    return () => window.clearTimeout(id);
  }, [open, q, recompute]);

  // 对话内容变化（流式、展开折叠）→ 刷新命中，保持当前位置
  useEffect(() => {
    if (!open || !root.current || !q) return;
    let timer = 0;
    const mo = new MutationObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => recompute(true), 250);
    });
    mo.observe(root.current, { subtree: true, childList: true, characterData: true });
    return () => {
      mo.disconnect();
      window.clearTimeout(timer);
    };
  }, [open, q, root, recompute]);

  useEffect(() => () => clearHighlights(), []);

  const step = (d: number) => {
    const n = ranges.current.length;
    if (!n) return;
    const idx = (curRef.current + d + n) % n;
    setCur(idx);
    paint(idx, true);
  };

  if (!open) return null;
  return (
    <div className="tr-findbar" role="search">
      <Search size={14} className="tr-findbar-icon" />
      <input ref={input} value={q} placeholder={t(L, "在对话中查找", "Find in conversation")}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") { e.preventDefault(); close(); }
          else if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); step(e.shiftKey ? -1 : 1); }
          else if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
          else if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
        }} />
      <span className="tr-findbar-count">{q ? (count ? `${cur + 1}/${count}${count >= 2000 ? "+" : ""}` : t(L, "无结果", "No results")) : ""}</span>
      <IconButton size="sm" icon={<ChevronUp />} label={t(L, "上一个", "Previous")} shortcut="↑" disabled={!count} onClick={() => step(-1)} />
      <IconButton size="sm" icon={<ChevronDown />} label={t(L, "下一个", "Next")} shortcut="↓" disabled={!count} onClick={() => step(1)} />
      <IconButton size="sm" icon={<X />} label={t(L, "关闭", "Close")} shortcut="Esc" onClick={close} />
    </div>
  );
}
