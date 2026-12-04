// 共享基础组件：所有界面都用这些，保证悬停 / 焦点 / 提示的一致性。
import {
  cloneElement, createContext, isValidElement, useCallback, useContext, useEffect, useLayoutEffect,
  useRef, useState, type CSSProperties, type ReactElement, type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { BRAND_BLADES } from "./brandPaths";
import "./ui.css";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export { cx };

/* ---------------- 原生 title → 主题提示 ---------------- */
// 浏览器原生 title 提示是系统白底样式，和界面不搭。全局接管：悬停到带 title 的元素时先把 title
// 挪走（不让原生提示出来），延迟后用 .ui-tip 显示；离开时还原。新代码直接写 title 也会自动统一。
export function TitleTooltips() {
  const [tip, setTip] = useState<{ text: string; x: number; y: number; b: number } | null>(null);
  useEffect(() => {
    let timer = 0;
    let cur: HTMLElement | null = null;
    const restore = () => {
      if (cur && cur.dataset.hTitle !== undefined) {
        cur.setAttribute("title", cur.dataset.hTitle);
        delete cur.dataset.hTitle;
      }
      cur = null;
    };
    const close = () => {
      window.clearTimeout(timer);
      setTip(null);
    };
    const over = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (!t || !(t instanceof Element)) return;
      if (cur && cur.contains(t)) return;
      const el = t.closest("[title]") as HTMLElement | null;
      close();
      restore();
      const text = el?.getAttribute("title") || "";
      if (!el || !text.trim()) return;
      cur = el;
      el.dataset.hTitle = text;
      el.removeAttribute("title");
      timer = window.setTimeout(() => {
        if (cur !== el || !el.isConnected) return;
        const r = el.getBoundingClientRect();
        setTip({ text, x: r.left + r.width / 2, y: r.top, b: r.bottom });
      }, 400);
    };
    const out = (e: MouseEvent) => {
      if (cur && !(e.relatedTarget instanceof Node && cur.contains(e.relatedTarget))) {
        close();
        restore();
      }
    };
    document.addEventListener("mouseover", over, true);
    document.addEventListener("mouseout", out, true);
    document.addEventListener("mousedown", close, true);
    document.addEventListener("scroll", close, true);
    window.addEventListener("blur", close);
    return () => {
      document.removeEventListener("mouseover", over, true);
      document.removeEventListener("mouseout", out, true);
      document.removeEventListener("mousedown", close, true);
      document.removeEventListener("scroll", close, true);
      window.removeEventListener("blur", close);
      close();
      restore();
    };
  }, []);
  return tip ? <FloatingTip {...tip} /> : null;
}

/** 贴着锚点上方显示；左右超出窗口时挪回来，上方放不下时翻到下方。 */
function FloatingTip({ text, x, y, b }: { text: string; x: number; y: number; b: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [st, setSt] = useState<CSSProperties>({ left: x, top: y, visibility: "hidden" });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const w = el.offsetWidth, h = el.offsetHeight, m = 8;
    const left = Math.min(Math.max(x - w / 2, m), window.innerWidth - w - m);
    const top = y - h - 6 >= m ? y - h - 6 : b + 6;
    setSt({ left, top });
  }, [x, y, b, text]);
  return createPortal(
    <div ref={ref} className="ui-tip ui-tip-wrap" style={st} role="tooltip"><span>{text}</span></div>,
    document.body,
  );
}

/* ---------------- Tooltip ---------------- */

type Side = "top" | "bottom" | "left" | "right";

export function Tooltip({ label, side = "top", children, delay = 350, shortcut, disabled = false }: {
  label: ReactNode; side?: Side; children: ReactElement; delay?: number; shortcut?: string; disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const anchor = useRef<HTMLElement | null>(null);
  const timer = useRef<number>(0);

  const show = useCallback(() => {
    window.clearTimeout(timer.current);
    if (disabled) return;
    timer.current = window.setTimeout(() => {
      const el = anchor.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const x = side === "left" ? r.left : side === "right" ? r.right : r.left + r.width / 2;
      const y = side === "top" ? r.top : side === "bottom" ? r.bottom : r.top + r.height / 2;
      setPos({ x, y });
      setOpen(true);
    }, delay);
  }, [delay, side, disabled]);
  const hide = useCallback(() => {
    window.clearTimeout(timer.current);
    setOpen(false);
  }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (disabled) hide();
  }, [disabled, hide]);

  if (!label || !isValidElement(children)) return children;
  const child = cloneElement(children as ReactElement<any>, {
    ref: (el: HTMLElement) => {
      anchor.current = el;
    },
    onMouseEnter: (e: any) => {
      (children.props as any).onMouseEnter?.(e);
      show();
    },
    onMouseLeave: (e: any) => {
      (children.props as any).onMouseLeave?.(e);
      hide();
    },
    onMouseDown: (e: any) => {
      (children.props as any).onMouseDown?.(e);
      hide();
    },
  });
  return (
    <>
      {child}
      {open && pos && createPortal(
        <div className={cx("ui-tip", `ui-tip-${side}`)} style={{ left: pos.x, top: pos.y }} role="tooltip">
          <span>{label}</span>
          {shortcut && <kbd className="ui-kbd">{shortcut}</kbd>}
        </div>,
        document.body,
      )}
    </>
  );
}

/* ---------------- Buttons ---------------- */

export function Button({ children, variant = "secondary", size = "md", className, ...rest }: {
  variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md";
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className={cx("ui-btn", `ui-btn-${variant}`, `ui-btn-${size}`, className)} {...rest}>
      {children}
    </button>
  );
}

export function IconButton({ icon, label, shortcut, side, active, size = "md", className, ...rest }: {
  icon: ReactNode; label: string; shortcut?: string; side?: Side; active?: boolean; size?: "sm" | "md" | "lg";
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <Tooltip label={label} shortcut={shortcut} side={side}>
      <button aria-label={label} className={cx("ui-icon-btn", `ui-icon-${size}`, active && "is-active", className)} {...rest}>
        {icon}
      </button>
    </Tooltip>
  );
}

/* ---------------- Popover / Menu ---------------- */

export function Popover({ open, onClose, anchor, children, placement = "bottom-start", className, style }: {
  open: boolean; onClose: () => void; anchor: HTMLElement | null; children: ReactNode;
  placement?: "bottom-start" | "bottom-end" | "top-start" | "top-end"; className?: string; style?: CSSProperties;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [xy, setXy] = useState<{ left: number; top: number } | null>(null);
  useLayoutEffect(() => {
    if (!open || !anchor || !ref.current) return;
    const el = ref.current;
    const place = () => {
      const a = anchor.getBoundingClientRect();
      const m = el.getBoundingClientRect();
      let left = placement.endsWith("end") ? a.right - m.width : a.left;
      let top = placement.startsWith("top") ? a.top - m.height - 6 : a.bottom + 6;
      left = Math.max(8, Math.min(left, window.innerWidth - m.width - 8));
      if (top + m.height > window.innerHeight - 8) top = a.top - m.height - 6;
      top = Math.max(8, Math.min(top, window.innerHeight - m.height - 8));   // 比窗口还高时由 max-height 截断并滚动
      setXy((p) => (p && p.left === left && p.top === top ? p : { left, top }));
    };
    place();
    // 内容换页 / 展开时尺寸会变（如账号菜单切到"开发者"页），跟着重新定位
    const ro = new ResizeObserver(place);
    ro.observe(el);
    window.addEventListener("resize", place);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [open, anchor, placement]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (ref.current?.contains(t) || anchor?.contains(t)) return;
      onClose();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("mousedown", onDown, true);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose, anchor]);
  if (!open) return null;
  return createPortal(
    <div ref={ref} className={cx("ui-popover", className)}
      style={{ ...(style || {}), left: xy?.left ?? -9999, top: xy?.top ?? -9999 }}>
      {children}
    </div>,
    document.body,
  );
}

export interface MenuItem {
  key: string;
  label: ReactNode;
  icon?: ReactNode;
  hint?: ReactNode;
  shortcut?: string;
  danger?: boolean;
  checked?: boolean;
  disabled?: boolean;
  onSelect?: () => void;
  separator?: boolean;
  header?: boolean;
  submenu?: boolean;   // 右侧画箭头：点了换到下一级页面
}

export function Menu({ items, onClose }: { items: MenuItem[]; onClose: () => void }) {
  return (
    <div className="ui-menu" role="menu">
      {items.map((it) =>
        it.separator ? <div key={it.key} className="ui-menu-sep" /> :
        it.header ? <div key={it.key} className="ui-menu-header">{it.label}</div> : (
          <button key={it.key} role="menuitem" disabled={it.disabled}
            className={cx("ui-menu-item", it.danger && "is-danger", it.checked && "is-checked")}
            onClick={() => {
              onClose();
              it.onSelect?.();
            }}>
            {it.icon && <span className="ui-menu-icon">{it.icon}</span>}
            <span className="ui-menu-label">{it.label}{it.hint && <span className="ui-menu-hint">{it.hint}</span>}</span>
            {it.shortcut && <kbd className="ui-kbd">{it.shortcut}</kbd>}
            {it.submenu && <span className="ui-menu-sub">›</span>}
            {it.checked !== undefined && <span className="ui-menu-check">{it.checked ? "✓" : ""}</span>}
          </button>
        ))}
    </div>
  );
}

/** 按钮 + 下拉菜单的便捷组合 */
export function MenuButton({ trigger, items, placement }: {
  trigger: (props: { onClick: () => void; ref: (el: HTMLElement | null) => void; open: boolean }) => ReactNode;
  items: MenuItem[] | (() => MenuItem[]); placement?: "bottom-start" | "bottom-end" | "top-start" | "top-end";
}) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const close = useCallback(() => setOpen(false), []);
  return (
    <>
      {trigger({ onClick: () => setOpen((o) => !o), ref: setAnchor, open })}
      <Popover open={open} onClose={close} anchor={anchor} placement={placement}>
        <Menu items={typeof items === "function" ? items() : items} onClose={close} />
      </Popover>
    </>
  );
}

/* ---------------- Dialog ---------------- */

const DialogDepth = createContext(0);

export function Dialog({ open, onClose, title, children, footer, width = 520, className }: {
  open: boolean; onClose: () => void; title?: ReactNode; children: ReactNode; footer?: ReactNode;
  width?: number | string; className?: string;
}) {
  const depth = useContext(DialogDepth);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <DialogDepth.Provider value={depth + 1}>
      <div className="ui-scrim" style={{ zIndex: 1000 + depth * 10 }} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
        <div className={cx("ui-dialog", className)} style={{ width }} role="dialog" aria-modal="true">
          {title && <div className="ui-dialog-title">{title}</div>}
          <div className="ui-dialog-body">{children}</div>
          {footer && <div className="ui-dialog-footer">{footer}</div>}
        </div>
      </div>
    </DialogDepth.Provider>,
    document.body,
  );
}

/* ---------------- Inputs ---------------- */

export function Switch({ checked, onChange, disabled, label }: {
  checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label?: string;
}) {
  return (
    <button role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      className={cx("ui-switch", checked && "is-on")} onClick={() => onChange(!checked)}>
      <span className="ui-switch-knob" />
    </button>
  );
}

/** 品牌标志：五片月牙涡旋。animate=true 时作为“正在生成”的加载动画（整体旋转 + 叶片依次呼吸）。 */
export function BrandMark({ size = 20, animate = false, className }: { size?: number; animate?: boolean; className?: string }) {
  return (
    <svg className={cx("ui-brand", animate && "is-animated", className)} width={size} height={size}
      viewBox="0 0 100 100" fill="currentColor" aria-hidden="true">
      <g className="ui-brand-spin">
        {BRAND_BLADES.map((d, i) => <path key={i} d={d} style={{ animationDelay: `${(i - BRAND_BLADES.length) * 0.32}s` }} />)}
      </g>
    </svg>
  );
}

export function Spinner({ size = 14 }: { size?: number }) {
  return <span className="ui-spinner" style={{ width: size, height: size }} />;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="ui-kbd">{children}</kbd>;
}

/* ---------------- Toasts ---------------- */

let pushToastImpl: ((text: string, tone?: "info" | "ok" | "error") => void) | null = null;
export function pushToast(text: string, tone: "info" | "ok" | "error" = "info") {
  pushToastImpl?.(text, tone);
}

export function ToastHost() {
  const [items, setItems] = useState<{ id: number; text: string; tone: string }[]>([]);
  useEffect(() => {
    let id = 0;
    pushToastImpl = (text, tone = "info") => {
      const n = ++id;
      setItems((xs) => [...xs.slice(-3), { id: n, text, tone }]);
      window.setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== n)), 3600);
    };
    return () => {
      pushToastImpl = null;
    };
  }, []);
  return createPortal(
    <div className="ui-toasts">
      {items.map((t) => <div key={t.id} className={cx("ui-toast", `is-${t.tone}`)}>{t.text}</div>)}
    </div>,
    document.body,
  );
}
