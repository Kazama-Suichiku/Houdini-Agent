// 设置 / 弹窗 / 侧面板共用的小部件（在 components/ui 基础组件之上）。
import { forwardRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { Dialog, IconButton, cx } from "../ui";
import { useModalLayer } from "./rpc";
import "./kit.css";

/** 带层级判断的 Dialog：只有最上层响应 Esc / 点遮罩关闭 */
export function Modal({ open, onClose, title, subtitle, children, footer, width = 480, className, closeLabel = "关闭" }: {
  open: boolean; onClose: () => void; title?: ReactNode; subtitle?: ReactNode; children: ReactNode;
  footer?: ReactNode; width?: number | string; className?: string; closeLabel?: string;
}) {
  const isTop = useModalLayer(open);
  const guarded = () => {
    if (isTop()) onClose();
  };
  return (
    <Dialog open={open} onClose={guarded} width={width} className={cx("kit-modal", className)} footer={footer}
      title={title !== undefined ? (
        <div className="kit-modal-head">
          <div className="kit-modal-titles">
            <div className="kit-modal-title">{title}</div>
            {subtitle && <div className="kit-modal-sub">{subtitle}</div>}
          </div>
          <IconButton icon={<X />} label={closeLabel} size="sm" onClick={onClose} />
        </div>
      ) : undefined}>
      {children}
    </Dialog>
  );
}

/** 设置行：左侧标题 + 一行说明，右侧控件 */
export function Row({ label, desc, children, stack, className }: {
  label: ReactNode; desc?: ReactNode; children?: ReactNode; stack?: boolean; className?: string;
}) {
  return (
    <div className={cx("kit-row", stack && "is-stack", className)}>
      <div className="kit-row-text">
        <div className="kit-row-label">{label}</div>
        {desc && <div className="kit-row-desc">{desc}</div>}
      </div>
      {children !== undefined && <div className="kit-row-control">{children}</div>}
    </div>
  );
}

export function Section({ title, actions, children, className }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={cx("kit-section", className)}>
      {(title || actions) && (
        <div className="kit-section-head">
          {title && <h3 className="kit-section-title">{title}</h3>}
          {actions && <div className="kit-section-actions">{actions}</div>}
        </div>
      )}
      <div className="kit-section-body">{children}</div>
    </section>
  );
}

export function Segmented<T extends string>({ value, options, onChange, size = "md", disabled }: {
  value: T; options: { key: T; label: ReactNode; icon?: ReactNode }[]; onChange: (k: T) => void;
  size?: "sm" | "md"; disabled?: boolean;
}) {
  return (
    <div className={cx("kit-seg", `kit-seg-${size}`)} role="radiogroup">
      {options.map((o) => (
        <button key={o.key} role="radio" aria-checked={value === o.key} disabled={disabled}
          className={cx("kit-seg-item", value === o.key && "is-on")} onClick={() => onChange(o.key)}>
          {o.icon}
          <span>{o.label}</span>
        </button>
      ))}
    </div>
  );
}

export const TextInput = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement> & { mono?: boolean }>(
  function TextInput({ className, mono, ...rest }, ref) {
    return <input ref={ref} className={cx("kit-input", mono && "is-mono", className)} spellCheck={false} {...rest} />;
  },
);

export const TextArea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement> & { mono?: boolean }>(
  function TextArea({ className, mono, ...rest }, ref) {
    return <textarea ref={ref} className={cx("kit-textarea", mono && "is-mono", className)} spellCheck={false} {...rest} />;
  },
);

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="kit-field">
      <span className="kit-field-label">{label}</span>
      {children}
      {hint && <span className="kit-field-hint">{hint}</span>}
    </label>
  );
}

export function Badge({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "ok" | "warn" | "danger" | "accent" | "info" }) {
  return <span className={cx("kit-badge", `is-${tone}`)}>{children}</span>;
}

export function Empty({ icon, title, desc, children }: { icon?: ReactNode; title: ReactNode; desc?: ReactNode; children?: ReactNode }) {
  return (
    <div className="kit-empty">
      {icon && <div className="kit-empty-icon">{icon}</div>}
      <div className="kit-empty-title">{title}</div>
      {desc && <div className="kit-empty-desc">{desc}</div>}
      {children && <div className="kit-empty-actions">{children}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, items, onChange, className }: {
  value: T; items: { key: T; label: ReactNode; count?: number }[]; onChange: (k: T) => void; className?: string;
}) {
  return (
    <div className={cx("kit-tabs", className)} role="tablist">
      {items.map((it) => (
        <button key={it.key} role="tab" aria-selected={value === it.key}
          className={cx("kit-tab", value === it.key && "is-on")} onClick={() => onChange(it.key)}>
          {it.label}
          {it.count !== undefined && <span className="kit-tab-count">{it.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Progress({ value, tone = "accent" }: { value: number; tone?: "accent" | "info" | "warn" }) {
  const v = Math.max(0, Math.min(1, value || 0));
  return (
    <div className={cx("kit-progress", `is-${tone}`)}>
      <div className="kit-progress-fill" style={{ width: `${v * 100}%` }} />
    </div>
  );
}

export function fmtK(n: number | undefined | null) {
  const v = Math.round(Number(n || 0));
  if (Math.abs(v) >= 1_000_000) return (v / 1_000_000).toFixed(2) + "M";
  if (Math.abs(v) >= 1000) return (v / 1000).toFixed(1) + "k";
  return String(v);
}
