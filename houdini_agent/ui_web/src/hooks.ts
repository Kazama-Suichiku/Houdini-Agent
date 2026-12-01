import { useEffect, useRef } from "react";
import { onEvent } from "./bridge";
import { useApp } from "./store";

/** 订阅 Controller 信号（toast、openSettingsDialog …）。每次发射都会触发，不会丢。 */
export function useSignal(name: string, handler: (...args: any[]) => void) {
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(
    () =>
      onEvent((ev) => {
        if (ev.kind === "signal" && (ev.data as any).name === name) ref.current(...((ev.data as any).args || []));
      }),
    [name],
  );
}

/** 当前语言下的文案（Controller.tr 的同一张表在后端；前端只做中英二选一的简单切换） */
export function useLang(): "zh" | "en" {
  return (useApp((s) => s.ctl.lang) as "zh" | "en") || "zh";
}

export function t(lang: "zh" | "en", zh: string, en: string) {
  return lang === "en" ? en : zh;
}
