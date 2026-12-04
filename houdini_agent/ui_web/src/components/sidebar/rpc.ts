// 侧栏 / 顶栏 / 输入框 / 首页 / 命令面板共用的小工具：
//  - query(): 调 Controller Slot；浏览器 mock 模式下优先用 src/dev/mock-shell.ts 的合成数据。
//  - useQuery(): 读一个只读 Slot 的结果，并在指定信号 / 属性变化时重新读取。
//  - openDialog / openPanel: 打开工程师 C 负责的对话框 / 面板（本地事件）。
import { useCallback, useEffect, useRef, useState } from "react";
import { call, emitLocal, mockMode, onEvent } from "../../bridge";
import { useApp } from "../../store";

export async function query<T = any>(method: string, ...args: unknown[]): Promise<T> {
  if (mockMode) {
    const m = await import("../../dev/mock-shell");
    if (m.hasShellMock(method)) {
      console.info("[mock-shell]", method, args);
      return m.shellMock(method, args) as T;
    }
  }
  return call<T>(method, ...args);
}

/** 调用会改变状态的 Slot；失败只记日志（后端会自己 toast）。返回 Slot 的返回值。 */
export function act<T = any>(method: string, ...args: unknown[]): Promise<T | undefined> {
  return query<T>(method, ...args).catch((e) => {
    console.warn("[act]", method, e);
    return undefined;
  });
}

/* ---------- 帮助菜单的外链 ---------- */
const REPO = "https://github.com/Kazama-Suichiku/Houdini-Agent";
export const HELP_URLS = { site: "https://houdini-agent.com", issues: REPO + "/issues/new" };

/** 使用说明（F1）：仓库 README，中文界面打开中文版 */
export function openHelp(lang: string) {
  act("openExternalUrl", lang === "en" ? REPO + "#readme" : REPO + "/blob/main/README_CN.md");
}

/** 发送反馈：先把诊断信息复制到剪贴板（后端 toast 提示），再打开新建 issue 页 */
export function sendFeedback() {
  act("copyDiagnostics").then(() => act("openExternalUrl", HELP_URLS.issues));
}

export function hasSlot(name: string): boolean {
  const m = useApp.getState().methods?.controller;
  return Array.isArray(m) && m.includes(name);
}

/**
 * 读取 Slot 结果，并在 `signals`（Controller 信号名）或 `deps`（属性值）变化时刷新。
 * `enabled=false` 时不读取（比如弹层未打开）。
 */
export function useQuery<T>(method: string, args: unknown[], opts: {
  signals?: string[]; deps?: unknown[]; enabled?: boolean; initial: T; map?: (raw: any) => T;
}): [T, () => void] {
  const { signals = [], deps = [], enabled = true, initial, map } = opts;
  const [val, setVal] = useState<T>(initial);
  const seq = useRef(0);
  const mapRef = useRef(map);
  mapRef.current = map;
  const argKey = JSON.stringify(args);
  const refresh = useCallback(() => {
    const n = ++seq.current;
    query(method, ...(JSON.parse(argKey) as unknown[]))
      .then((r) => {
        if (n !== seq.current) return;
        setVal(mapRef.current ? mapRef.current(r) : (r ?? initial));
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [method, argKey]);
  useEffect(() => {
    if (enabled) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, refresh, ...deps]);
  const sigKey = signals.join(",");
  useEffect(() => {
    if (!enabled || !sigKey) return;
    const names = new Set(sigKey.split(","));
    return onEvent((ev) => {
      if (ev.kind === "signal" && names.has((ev.data as any).name)) refresh();
    });
  }, [enabled, sigKey, refresh]);
  return [val, refresh];
}

/** 订阅本地事件（emitLocal 发出的） */
export function useLocalEvent(kind: string, handler: (data: any) => void) {
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(() => onEvent((ev) => {
    if (ev.kind === kind) ref.current(ev.data);
  }), [kind]);
}

export function openDialog(name: string, extra: Record<string, unknown> = {}) {
  emitLocal("ui:open-dialog", { name, ...extra });
}
export function openPanel(name: string, extra: Record<string, unknown> = {}) {
  emitLocal("ui:open-panel", { name, ...extra });
}

/** 输入焦点是否在可编辑元素里（全局快捷键据此避让） */
export function isTyping(e: KeyboardEvent | Event): boolean {
  const el = (e.target as HTMLElement | null) || null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

export interface SessionItem {
  idx: number; id: string; title: string; active: boolean; time: string; pinned: boolean;
  parent_id: string; depth: number; has_children: boolean; updated?: number;
  /** 正在运行（前台或后台）；unread = 在后台跑完、还没切回去看 */
  running?: boolean; unread?: boolean;
}

/** 会话列表（sessionsChanged 时刷新）。多个组件共用一次读取。 */
let sessCache: SessionItem[] = [];
const sessSubs = new Set<(s: SessionItem[]) => void>();
let sessInflight = 0;
let sessHooked = false;
export function refreshSessions() {
  const n = ++sessInflight;
  query<SessionItem[]>("sessionItems").then((r) => {
    if (n !== sessInflight) return;
    sessCache = Array.isArray(r) ? r : [];
    sessSubs.forEach((f) => f(sessCache));
  }).catch(() => {});
}
export function useSessions(): SessionItem[] {
  const [s, setS] = useState<SessionItem[]>(sessCache);
  useEffect(() => {
    sessSubs.add(setS);
    if (!sessHooked) {
      sessHooked = true;
      onEvent((ev) => {
        if (ev.kind === "signal" && (ev.data as any).name === "sessionsChanged") refreshSessions();
        else if (ev.kind === "state" && (ev.data as any).values && "lang" in (ev.data as any).values) refreshSessions();
      });
    }
    refreshSessions();
    return () => {
      sessSubs.delete(setS);
    };
  }, []);
  return s;
}
