// 全局快速指令窗（宿主 quick_window.py，URL #quick）：浮在 Houdini 上的单行输入条。
import { useEffect, useRef, useState } from "react";
import { ArrowUp } from "lucide-react";
import { callTarget } from "../bridge";
import { useCtl } from "../store";
import { useSignal, t, useLang } from "../hooks";
import { cx } from "../components/ui";
import "./quick.css";

export function QuickWindow() {
  const lang = useLang();
  const [text, setText] = useState("");
  const [raiseMain, setRaiseMain] = useState(true);
  const input = useRef<HTMLInputElement>(null);
  const connected = useCtl<boolean>("houdiniConnected");
  const scenePath = useCtl<string>("scenePath") || "/obj";
  const selection = useCtl<string>("sceneSelection") || "";

  const focus = () => {
    input.current?.focus();
    input.current?.select();
  };
  useEffect(focus, []);
  useSignal("focusRequested", focus);

  const submit = () => {
    const v = text.trim();
    if (!v) return;
    setText("");
    callTarget("quick", "submitPrompt", v, raiseMain);
  };

  return (
    <div className="quick" onKeyDown={(e) => e.key === "Escape" && callTarget("quick", "dismiss")}>
      <div className="quick-top" onMouseDown={(e) => {
        if (!(e.target as HTMLElement).closest("button")) callTarget("quick", "beginMove");
      }}>
        <span className={cx("quick-dot", connected && "is-on")} />
        <span className="quick-name">Houdini Agent</span>
        <span className="quick-ctx">{scenePath}{selection ? ` · ${selection}` : ""}</span>
        <button className={cx("quick-chip", raiseMain && "is-on")} onClick={() => setRaiseMain((v) => !v)}>
          {t(lang, "发送后唤起主窗", "Show main window")}
        </button>
        <button className="quick-esc" onClick={() => callTarget("quick", "dismiss")}>Esc</button>
      </div>
      <div className="quick-row">
        <input ref={input} value={text} onChange={(e) => setText(e.target.value)}
          placeholder={t(lang, "快速向 Houdini Agent 下指令…（Enter 发送，Esc 关闭）", "Ask Houdini Agent… (Enter to send, Esc to close)")}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }} />
        <button className="quick-send" disabled={!text.trim()} onClick={submit} aria-label="send"><ArrowUp /></button>
      </div>
    </div>
  );
}
