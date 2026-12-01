// 全局状态：Controller 属性、窗口属性、对话行。由 bridge 事件驱动，组件只读 + 调 call()。

import { create } from "zustand";
import type { BridgeEvent, Json, Row, Snapshot } from "./types";

export interface AppState {
  ready: boolean;
  ctl: Record<string, Json>;
  win: Record<string, Json> | null;
  methods: Record<string, string[]>;
  rows: Row[];
  /** 最近一次 controller 信号（组件可用 useSignal 订阅） */
  lastSignal: { name: string; args: Json[]; seq: number } | null;
  hydrate: (s: Snapshot) => void;
  apply: (ev: BridgeEvent) => void;
}

let seq = 0;

export const useApp = create<AppState>((set) => ({
  ready: false,
  ctl: {},
  win: null,
  methods: {},
  rows: [],
  lastSignal: null,
  hydrate: (s) =>
    set({ ready: true, ctl: s.controller || {}, win: s.window, methods: s.methods || {}, rows: s.rows || [] }),
  apply: (ev) =>
    set((st) => {
      switch (ev.kind) {
        case "state": {
          const d = ev.data as { target: string; values: Record<string, Json> };
          if (d.target === "window") return { win: { ...(st.win || {}), ...d.values } };
          return { ctl: { ...st.ctl, ...d.values } };
        }
        case "rows":
          return { rows: (ev.data as Row[]).filter(Boolean) };
        case "row": {
          const { row, count } = ev.data as { row: Row; count: number };
          const rows = st.rows.slice(0, count);
          rows[row.index] = row;
          return { rows };
        }
        case "signal": {
          const d = ev.data as { name: string; args: Json[] };
          return { lastSignal: { name: d.name, args: d.args || [], seq: ++seq } };
        }
        default:
          return {};
      }
    }),
}));

/** 读取单个 Controller 属性 */
export function useCtl<T = Json>(key: string): T {
  return useApp((s) => s.ctl[key]) as T;
}

/** 读取单个窗口属性（嵌入 Houdini 时为 undefined） */
export function useWin<T = Json>(key: string): T | undefined {
  return useApp((s) => (s.win ? s.win[key] : undefined)) as T | undefined;
}
