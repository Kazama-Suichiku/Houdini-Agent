// QWebChannel 客户端：连接 Python 侧 WebBridge（registerObject("hagent")）。
// 浏览器里直接打开（npm run dev）时没有 qt.webChannelTransport，自动进入 mock 模式，
// 用 src/dev/fixture.ts 的假数据渲染，方便调样式。

import type { Snapshot, BridgeEvent } from "./types";

declare global {
  interface Window {
    qt?: { webChannelTransport: unknown };
    QWebChannel?: new (transport: unknown, cb: (ch: { objects: Record<string, any> }) => void) => unknown;
  }
}

type Handler = (ev: BridgeEvent) => void;

let backend: any = null;
const handlers = new Set<Handler>();
export let mockMode = false;

export function onEvent(h: Handler): () => void {
  handlers.add(h);
  return () => handlers.delete(h);
}

function dispatch(kind: string, json: string) {
  let data: any;
  try {
    data = JSON.parse(json);
  } catch {
    return;
  }
  const ev = { kind, data } as BridgeEvent;
  handlers.forEach((h) => h(ev));
}

export function connect(): Promise<Snapshot> {
  if (window.qt && window.QWebChannel) {
    return new Promise((resolve) => {
      new window.QWebChannel!(window.qt!.webChannelTransport, (ch) => {
        backend = ch.objects.hagent;
        backend.event.connect((kind: string, json: string) => dispatch(kind, json));
        backend.snapshot((s: string) => resolve(JSON.parse(s)));
      });
    });
  }
  mockMode = true;
  return import("./dev/fixture").then((m) => m.mockSnapshot());
}

/** 调用任意已暴露对象（controller / window / 宿主额外注册的如 quick）上的 Slot */
export function callTarget<T = any>(target: string, method: string, ...args: unknown[]): Promise<T> {
  return rawCall(target, method, args);
}

function rawCall(target: string, method: string, args: unknown[]): Promise<any> {
  if (!backend) {
    if (mockMode) {
      return import("./dev/fixture").then((m) => m.mockCall(target, method, args));
    }
    return Promise.reject(new Error("bridge not connected"));
  }
  return new Promise((resolve, reject) => {
    backend.call(target, method, JSON.stringify(args), (res: string) => {
      const r = JSON.parse(res);
      if (r.ok) resolve(r.result);
      else {
        console.error(`[bridge] ${target}.${method} failed:`, r.error);
        reject(new Error(r.error));
      }
    });
  });
}

/** 调用 Controller 上的 Slot：call("send", "你好") */
export function call<T = any>(method: string, ...args: unknown[]): Promise<T> {
  return rawCall("controller", method, args);
}

/** 调用窗口宿主（独立 App 的无边框窗口）上的 Slot；嵌入 Houdini 时不存在 */
export function callWindow<T = any>(method: string, ...args: unknown[]): Promise<T> {
  return rawCall("window", method, args);
}

/** 本地事件（前端组件之间），与后端无关 */
export function emitLocal(kind: string, data: unknown) {
  handlers.forEach((h) => h({ kind: kind as any, data } as BridgeEvent));
}
