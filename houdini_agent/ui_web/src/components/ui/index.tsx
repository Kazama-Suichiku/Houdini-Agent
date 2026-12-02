// 共享基础组件：所有界面都用这些，保证悬停 / 焦点 / 提示的一致性。
import {
  cloneElement, createContext, isValidElement, useCallback, useContext, useEffect, useLayoutEffect,
  useRef, useState, type CSSProperties, type ReactElement, type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import "./ui.css";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export { cx };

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
    const a = anchor.getBoundingClientRect();
    const m = ref.current.getBoundingClientRect();
    let left = placement.endsWith("end") ? a.right - m.width : a.left;
    let top = placement.startsWith("top") ? a.top - m.height - 6 : a.bottom + 6;
    left = Math.max(8, Math.min(left, window.innerWidth - m.width - 8));
    if (top + m.height > window.innerHeight - 8) top = a.top - m.height - 6;
    if (top < 8) top = 8;
    setXy({ left, top });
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
