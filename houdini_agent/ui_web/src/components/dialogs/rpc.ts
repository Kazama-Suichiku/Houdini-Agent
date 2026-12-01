// 设置 / 弹窗 / 侧面板共用的调用助手。
// - rpc(): 等同 bridge.call；浏览器 mock 模式下先查 src/dev/mock-panels.ts 的合成数据。
// - useRpc(): 拉一次数据，并在指定 Controller 信号或依赖变化时重新拉取。
// - useModalLayer(): 多层弹窗时只让最上层响应 Esc / 关闭（设置窗里再弹确认框时用）。
import { useCallback, useEffect, useRef, useState } from "react";
import { call, emitLocal, mockMode, onEvent } from "../../bridge";

export async function rpc<T = any>(method: string, ...args: unknown[]): Promise<T> {
  if (mockMode) {
    const m = await import("../../dev/mock-panels");
    if (method in m.mockHandlers) return (m.mockHandlers as any)[method](...args) as T;
  }
  return call<T>(method, ...args);
}

/** 同 rpc，但吞掉异常（UI 读取类调用用） */
export async function rpcSafe<T = any>(fallback: T, method: string, ...args: unknown[]): Promise<T> {
  try {
    const r = await rpc<T>(method, ...args);
    return (r === null || r === undefined ? fallback : r) as T;
  } catch {
    return fallback;
  }
}

/** 部分 Slot 返回 JSON 字符串（templateLibrary / saveTemplate …），统一解析 */
export function parseJson<T>(v: unknown, fallback: T): T {
  if (v && typeof v === "object") return v as T;
  if (typeof v !== "string" || !v) return fallback;
  try {
    return JSON.parse(v) as T;
  } catch {
    return fallback;
  }
}

/**
 * 读取型 Slot 的数据钩子。signals：收到这些 Controller 信号时重拉；deps：依赖变化时重拉。
 * enabled=false 时不拉（弹窗未打开时省调用）。
 */
export function useRpc<T>(method: string, args: unknown[], fallback: T, opts: {
  signals?: string[]; deps?: unknown[]; enabled?: boolean;
} = {}): { data: T; reload: () => void; loading: boolean } {
  const { signals = [], deps = [], enabled = true } = opts;
  const [data, setData] = useState<T>(fallback);
  const [loading, setLoading] = useState(false);
  const argKey = JSON.stringify(args);
  const seq = useRef(0);
  const reload = useCallback(() => {
    if (!enabled) return;
    const n = ++seq.current;
    setLoading(true);
    rpcSafe<T>(fallback, method, ...JSON.parse(argKey)).then((r) => {
      if (n !== seq.current) return;
      setData(r);
      setLoading(false);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [method, argKey, enabled]);
  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reload, ...deps]);
  const sigKey = signals.join(",");
  useEffect(() => {
    if (!sigKey || !enabled) return;
    const names = new Set(sigKey.split(","));
    return onEvent((ev) => {
      if (ev.kind === "signal" && names.has((ev.data as any).name)) reload();
    });
  }, [sigKey, reload, enabled]);
  return { data, reload, loading };
}

/* ---------------- modal layering ---------------- */

const stack: number[] = [];
let nextId = 1;

/** 打开时登记到全局弹窗栈；isTop() 在事件发生时判断自己是不是最上层 */
export function useModalLayer(open: boolean) {
  const id = useRef(0);
  if (!id.current) id.current = nextId++;
  useEffect(() => {
    if (!open) return;
    const me = id.current;
    stack.push(me);
    return () => {
      const i = stack.lastIndexOf(me);
      if (i >= 0) stack.splice(i, 1);
    };
  }, [open]);
  return useCallback(() => stack[stack.length - 1] === id.current, []);
}

/* ---------------- local UI events ---------------- */

export function openDialog(name: string, extra: Record<string, unknown> = {}) {
  emitLocal("ui:open-dialog", { name, ...extra });
}

export function openPanel(name: string, extra: Record<string, unknown> = {}) {
  emitLocal("ui:open-panel", { name, ...extra });
}

/** 前端本地偏好（没有后端属性的显示项，如自动滚动）。改动后广播 ui:prefs */
const PREF_KEY = "hagent.ui.prefs";
export interface LocalPrefs {
  autoScroll: boolean;
}
const PREF_DEFAULT: LocalPrefs = { autoScroll: true };
export function readPrefs(): LocalPrefs {
  try {
    return { ...PREF_DEFAULT, ...(JSON.parse(localStorage.getItem(PREF_KEY) || "{}") as Partial<LocalPrefs>) };
  } catch {
    return { ...PREF_DEFAULT };
  }
}
export function writePrefs(p: Partial<LocalPrefs>) {
  const next = { ...readPrefs(), ...p };
  try {
    localStorage.setItem(PREF_KEY, JSON.stringify(next));
  } catch {
    /* 存储不可用时仅本次生效 */
  }
  emitLocal("ui:prefs", next);
  return next;
}
