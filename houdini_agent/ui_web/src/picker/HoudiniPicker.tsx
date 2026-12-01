// Houdini 版本选择框（宿主 houdini_picker.py，URL #picker）。controller target 是 _PickerBridge。
import { useEffect, useState } from "react";
import { X, Check } from "lucide-react";
import { call } from "../bridge";
import { useCtl } from "../store";
import { t, useLang } from "../hooks";
import { Button, cx } from "../components/ui";
import "./picker.css";

interface Install { version: string; path: string; exe?: string }

export function HoudiniPicker() {
  const lang = useLang();
  const installs = (useCtl<Install[]>("installs") || []) as Install[];
  const [sel, setSel] = useState(0);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") call("cancel");
      if (e.key === "Enter" && installs.length) call("choose", sel);
      if (e.key === "ArrowDown") setSel((i) => Math.min(installs.length - 1, i + 1));
      if (e.key === "ArrowUp") setSel((i) => Math.max(0, i - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [installs.length, sel]);

  return (
    <div className="picker">
      <div className="picker-head" onMouseDown={(e) => {
        if (!(e.target as HTMLElement).closest("button")) call("beginMove");
      }}>
        <div className="picker-title">{t(lang, "选择要连接的 Houdini", "Choose a Houdini to connect")}</div>
        <button className="picker-x" aria-label="close" onClick={() => call("cancel")}><X /></button>
      </div>
      <p className="picker-desc">
        {t(lang, "创建节点、读取场景和执行代码需要连上 Houdini。选一个 19.5 或更高的版本，Agent 会启动它并自动连接。",
          "Creating nodes, reading the scene and running code need a connected Houdini. Pick version 19.5 or newer; the agent starts it and connects.")}
      </p>
      {installs.length ? (
        <div className="picker-list" role="listbox">
          {installs.map((it, i) => (
            <button key={it.path + i} role="option" aria-selected={i === sel}
              className={cx("picker-item", i === sel && "is-sel")} onClick={() => setSel(i)}
              onDoubleClick={() => call("choose", i)}>
              <div className="picker-item-main">
                <div className="picker-ver">Houdini {it.version}</div>
                <div className="picker-path">{it.path}</div>
              </div>
              {i === sel && <Check className="picker-check" />}
            </button>
          ))}
        </div>
      ) : (
        <div className="picker-empty">
          <div className="picker-empty-title">{t(lang, "没有找到 Houdini 19.5 或更高版本", "No Houdini 19.5+ found")}</div>
          <div className="picker-empty-sub">{t(lang, "以后可以在 Agent 里再连接 Houdini。", "You can connect Houdini from the agent later.")}</div>
        </div>
      )}
      <div className="picker-foot">
        <Button variant="ghost" onClick={() => call("cancel")}>{t(lang, "稍后再说", "Not now")}</Button>
        <Button variant="primary" disabled={!installs.length} onClick={() => call("choose", sel)}>
          {t(lang, "打开 Houdini", "Open Houdini")}
        </Button>
      </div>
    </div>
  );
}
