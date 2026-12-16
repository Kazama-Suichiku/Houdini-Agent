// 对话区：居中阅读栏 + 贴底滚动（用户上翻则停止跟随）+ "回到最新"按钮 + 会话内查找（Ctrl+F）。
// 运行状态行由 Composer 显示（statusPhase），这里不重复。
import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";
import type { Row } from "../../types";
import { mockMode, onEvent } from "../../bridge";
import { useApp, useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { cx } from "../ui";
import { AiMessage, PlanRow, UnknownRow, UserMessage } from "./Messages";
import { LightboxHost } from "./Lightbox";
import { readPrefs } from "../dialogs/rpc";
import { FindBar } from "./FindBar";
import "./transcript.css";
import { PendingSteers } from "./Steer";

const NEAR = 48;

const RowView = memo(function RowView({ row, live, latest, running, highlighted, lazy }: {
  row: Row; live: boolean; latest: boolean; running: boolean; highlighted: boolean; lazy: boolean;
}) {
  return (
    <div className={cx("tr-row", `is-${row.type}`, latest && "is-latest", highlighted && "is-highlighted", lazy && "is-lazy")} data-row={row.index}>
      {row.type === "user" ? <UserMessage row={row} running={running} /> :
        row.type === "ai" ? <AiMessage row={row} live={live} running={running} /> :
        row.type === "plan" ? <PlanRow row={row} /> : <UnknownRow row={row} />}
    </div>
  );
});

export function Transcript() {
  const L = useLang();
  const rows = useApp((s) => s.rows);
  const running = !!useCtl<boolean>("running");
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const smoothing = useRef(false);
  // 上一次的 scrollTop：只有真的往上滚才取消贴底；内容变高后迟到的 scroll 事件不算
  const lastTop = useRef(0);
  // 设置 › 通用 ›「流式时自动滚动」（本地偏好，默认开）；关闭时流式期间不跟随到底部
  const autoScroll = useRef(readPrefs().autoScroll !== false);
  const [showJump, setShowJump] = useState(false);
  const [highlight, setHighlight] = useState(-1);

  const toBottom = useCallback((smooth = false) => {
    const el = scroller.current;
    if (!el) return;
    if (smooth) {
      smoothing.current = true;
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, []);

  // 开发：?mock=transcript 时载入覆盖全部块类型的合成数据
  useEffect(() => {
    if (import.meta.env.DEV && mockMode && /mock=transcript/.test(location.search)) {
      import("../../dev/mock-transcript").then((m) => useApp.setState({ rows: m.mockRows }));
    }
    // 开发：?demo=<名字> 时载入官网宣传视频用的脚本化演示（tools/record_promo.py 录屏）
    const demo = import.meta.env.DEV && mockMode ? new URLSearchParams(location.search).get("demo") : null;
    if (demo) import("../../dev/demo-player").then((m) => m.installDemo(demo));
  }, []);

  // 内容尺寸变化（流式增长、图片加载、展开折叠）→ 贴底时跟随
  useEffect(() => {
    const el = content.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      if (stick.current && autoScroll.current && !smoothing.current) {
        toBottom();
        return;
      }
      const sc = scroller.current;
      if (sc) {
        const sj = sc.scrollHeight - sc.clientHeight - sc.scrollTop > 200;
        setShowJump((v) => (v === sj ? v : sj));
      }
    });
    ro.observe(el);
    // 可视区变矮（输入框变高、排队托盘展开）时同样保持贴底
    if (scroller.current) ro.observe(scroller.current);
    return () => ro.disconnect();
  }, [toBottom]);

  useLayoutEffect(() => {
    if (stick.current && autoScroll.current) toBottom();
  }, [rows, running, toBottom]);

  // 切换会话（整表替换）→ 重新贴底；Ctrl+F 定位（ui:scroll-to-row {row}）→ 滚到该行并高亮
  useEffect(() => onEvent((ev) => {
    if (ev.kind === "rows") {
      stick.current = true;
      setShowJump(false);
      setHighlight(-1);
      requestAnimationFrame(() => toBottom());
    } else if (ev.kind === "ui:prefs") {
      const v = (ev.data as any)?.autoScroll;
      if (typeof v === "boolean") autoScroll.current = v;
    } else if (ev.kind === "ui:scroll-to-row") {
      if ((ev.data as any)?.source === "find") return;   // 查找栏已自行定位到命中处
      const idx = Number((ev.data as any)?.row ?? ev.data);
      const node = content.current?.querySelector<HTMLElement>(`[data-row="${idx}"]`);
      if (!node) return;
      stick.current = false;
      smoothing.current = false;
      node.scrollIntoView({ block: "center", behavior: "smooth" });
      setHighlight(idx);
    }
  }), [toBottom]);

  useEffect(() => {
    if (highlight < 0) return;
    const id = window.setTimeout(() => setHighlight(-1), 2600);
    return () => window.clearTimeout(id);
  }, [highlight]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const dist = el.scrollHeight - el.clientHeight - el.scrollTop;
    if (smoothing.current) {
      if (dist <= 2) smoothing.current = false;
      return;
    }
    const up = el.scrollTop < lastTop.current - 1;
    lastTop.current = el.scrollTop;
    if (dist <= NEAR) stick.current = true;
    else if (up) stick.current = false;
    const sj = dist > 200;
    setShowJump((v) => (v === sj ? v : sj));
  };
  const onWheel = (e: React.WheelEvent) => {
    if (e.deltaY < 0) {
      smoothing.current = false;
      stick.current = false;
    }
  };

  const lastAi = rows.length > 0 && rows[rows.length - 1]?.type === "ai" ? rows.length - 1 : -1;

  return (
    <div className="tr-wrap">
      <div className="tr-scroller" ref={scroller} onScroll={onScroll} onWheel={onWheel}
        onKeyDown={(e) => { if (["PageUp", "ArrowUp", "Home"].includes(e.key)) stick.current = false; }}>
        <div className="tr-column" ref={content}>
          {rows.map((r, i) => r && (
            <RowView key={r.rid ?? r.index} row={r} running={running} live={running && i === lastAi} latest={!running && i === lastAi}
              highlighted={highlight === r.index} lazy={i < rows.length - 4} />
          ))}
          <PendingSteers />
          <div className="tr-tail" />
        </div>
      </div>
      <button className={cx("tr-jump", showJump && "is-visible")} aria-label={t(L, "回到最新", "Jump to latest")}
        tabIndex={showJump ? 0 : -1}
        onClick={() => {
          stick.current = true;
          setShowJump(false);
          toBottom(true);
        }}>
        <ArrowDown size={16} />
      </button>
      <FindBar root={content} scroller={scroller} onNavigate={() => { stick.current = false; smoothing.current = false; }} />
      <LightboxHost />
    </div>
  );
}
