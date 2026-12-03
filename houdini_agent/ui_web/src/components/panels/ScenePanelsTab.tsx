// 场景面板：当前 .hip 里存的控制面板（用户操控场景的主要入口）。控件绑定节点参数；拖动 = 设参数（一步撤销），
// Houdini 里的改动经轮询同步回来。数据：refreshScenePanels() → scenePanelsData(JSON)；写操作的 Slot 见 scene_panel_mixin。
import { useEffect, useRef, useState } from "react";
import { AlertTriangle, BookmarkPlus, MousePointerClick, SlidersHorizontal, Trash2, X } from "lucide-react";
import { Button, IconButton, MenuButton, Switch, Tooltip, cx } from "../ui";
import { t, useLang, useSignal } from "../../hooks";
import { Empty } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";

interface Control { id: string; label: string; help?: string; node: string; parm: string; type: string; min?: number; max?: number; step?: number }
interface Group { title: string; controls: Control[] }
interface Panel { id: string; title: string; description?: string; scope?: string[]; groups: Group[]; presets?: { name: string; values: Record<string, unknown> }[] }
interface Status {
  ok: boolean; reason?: string; kind?: string; value?: unknown; min?: number; max?: number; min_strict?: boolean; max_strict?: boolean;
  items?: string[]; labels?: string[]; disabled?: boolean; size?: number;
}
interface Data { hip: string; panels: Panel[]; status: Record<string, Status> | null; error: string }

const POLL_MS = 2000;

export function ScenePanelsTab() {
  const lang = useLang();
  const [data, setData] = useState<Data | null>(null);
  const [sel, setSel] = useState("");
  const [presetName, setPresetName] = useState<string | null>(null);
  const editing = useRef(0);          // 用户正在拖动时不让轮询结果覆盖控件

  const refresh = () => rpc("refreshScenePanels").catch(() => {});
  useSignal("scenePanelsData", (json: string) => {
    try {
      const d = JSON.parse(json) as Data;
      setData((prev) => (d.status === null && prev ? { ...d, status: prev.status } : d));
    } catch {
      /* ignore */
    }
  });
  useSignal("houdiniInstancesChanged", refresh);
  useEffect(() => {
    refresh();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible" && Date.now() - editing.current > 1500) refresh();
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, []);

  const panels = data?.panels || [];
  const panel = panels.find((p) => p.id === sel) || panels[0];
  const status = data?.status || {};

  if (!data) return <div className="spn-wrap"><Empty title={t(lang, "正在读取场景面板…", "Loading scene panels…")} /></div>;
  if (!data.hip && data.error) {
    return <div className="spn-wrap"><Empty title={t(lang, "未连接 Houdini", "Houdini not connected")}
      desc={t(lang, "连接 Houdini 并打开场景后，这里显示这个场景的控制面板。", "Connect Houdini and open a scene to see its panels.")} /></div>;
  }
  if (!panel) {
    return <div className="spn-wrap"><Empty title={t(lang, "这个场景还没有控制面板", "No panels in this scene")}
      desc={t(lang, "跟 Agent 说「给这个场景做个控制面板」，它会把关键参数整理成滑块和开关，不用在节点里翻参数。",
        "Ask the agent to “make a control panel for this scene”: it gathers the key parameters into sliders and toggles.")} /></div>;
  }

  const set = (c: Control, v: unknown) => {
    editing.current = Date.now();
    setData((d) => d && ({ ...d, status: { ...(d.status || {}), [c.id]: { ...(d.status?.[c.id] || { ok: true }), value: v } } }));
    rpc("setScenePanelValue", panel.id, c.id, JSON.stringify(v)).catch(() => {});
  };

  return (
    <div className="spn-wrap">
      <div className="spn-head">
        {panels.length > 1 ? (
          <select className="spn-select" value={panel.id} onChange={(e) => setSel(e.target.value)}>
            {panels.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
        ) : <div className="spn-title"><SlidersHorizontal size={15} />{panel.title}</div>}
        <MenuButton placement="bottom-end" trigger={({ onClick, ref }) => (
          <button ref={ref} className="spn-icon-btn" aria-label={t(lang, "删除面板", "Delete panel")} onClick={onClick}><Trash2 size={14} /></button>)} items={[
          { key: "del", label: t(lang, "删除这个面板（参数不变）", "Delete this panel (parameters stay)"), danger: true,
            onSelect: () => { rpc("deleteScenePanel", panel.id).catch(() => {}); } }]} />
      </div>
      {panel.description && <div className="spn-desc">{panel.description}</div>}
      {data.error && <div className="spn-error"><AlertTriangle size={13} />{data.error}</div>}

      <div className="spn-presets">
        {(panel.presets || []).map((p) => (
          <span key={p.name} className="spn-preset">
            <button onClick={() => rpc("applyScenePanelPreset", panel.id, p.name).catch(() => {})}>{p.name}</button>
            <button className="spn-preset-x" aria-label={t(lang, "删除预设", "Delete preset")}
              onClick={() => rpc("deleteScenePanelPreset", panel.id, p.name).catch(() => {})}><X size={11} /></button>
          </span>
        ))}
        {presetName === null ? (
          <Tooltip label={t(lang, "把现在的值存成预设", "Save current values as a preset")}>
            <button className="spn-preset-add" onClick={() => setPresetName("")}><BookmarkPlus size={13} />{t(lang, "存为预设", "Save preset")}</button>
          </Tooltip>
        ) : (
          <form className="spn-preset-form" onSubmit={(e) => {
            e.preventDefault();
            if (presetName.trim()) rpc("saveScenePanelPreset", panel.id, presetName.trim()).catch(() => {});
            setPresetName(null);
          }}>
            <input autoFocus value={presetName} placeholder={t(lang, "预设名", "Preset name")}
              onChange={(e) => setPresetName(e.target.value)} onBlur={() => !presetName.trim() && setPresetName(null)} />
            <Button size="sm" type="submit">{t(lang, "保存", "Save")}</Button>
          </form>
        )}
      </div>

      {panel.groups.map((g) => (
        <section key={g.title} className="spn-group">
          <h4>{g.title}</h4>
          {g.controls.map((c) => (
            <ControlRow key={c.id} c={c} st={status[c.id]} lang={lang} onSet={(v) => set(c, v)}
              onPress={() => rpc("pressScenePanelButton", panel.id, c.id).catch(() => {})}
              onRemove={() => rpc("removeScenePanelControl", panel.id, c.id).catch(() => {})} />
          ))}
        </section>
      ))}
      <div className="spn-foot">{data.hip ? data.hip.split(/[\\/]/).pop() : ""}</div>
    </div>
  );
}

function ControlRow({ c, st, lang, onSet, onPress, onRemove }: {
  c: Control; st?: Status; lang: string; onSet: (v: unknown) => void; onPress: () => void; onRemove: () => void;
}) {
  const kind = c.type !== "auto" ? c.type : st?.kind || "float";
  if (st && !st.ok) {
    return (
      <div className="spn-row is-broken">
        <div className="spn-label">{c.label}<span className="spn-broken"><AlertTriangle size={12} />{st.reason}</span></div>
        <div className="spn-sub">{c.node} · {c.parm}</div>
        <IconButton size="sm" icon={<X />} label={t(lang as any, "从面板移除", "Remove from panel")} onClick={onRemove} />
      </div>
    );
  }
  if (kind === "button" && st) {
    return (
      <div className="spn-row" title={`${c.node} · ${c.parm}`}>
        <div className="spn-ctl"><Widget kind={kind} c={c} st={st} lang={lang} onSet={onSet} onPress={onPress} /></div>
        {c.help && <div className="spn-sub">{c.help}</div>}
      </div>
    );
  }
  return (
    <div className={cx("spn-row", st?.disabled && "is-disabled")} title={`${c.node} · ${c.parm}`}>
      <div className="spn-label">{c.label}</div>
      {c.help && <div className="spn-sub">{c.help}</div>}
      <div className="spn-ctl">
        {!st ? <span className="spn-sub">…</span> : <Widget kind={kind} c={c} st={st} lang={lang} onSet={onSet} onPress={onPress} />}
      </div>
    </div>
  );
}

function Widget({ kind, c, st, lang, onSet, onPress }: {
  kind: string; c: Control; st: Status; lang: string; onSet: (v: unknown) => void; onPress: () => void;
}) {
  if (kind === "button") return <Button size="sm" onClick={onPress}><MousePointerClick size={13} />{c.label}</Button>;
  if (kind === "toggle") return <Switch checked={!!st.value} onChange={(v: boolean) => onSet(v ? 1 : 0)} />;
  if (kind === "menu") {
    const items = st.items || [];
    return (
      <select className="spn-select" value={String(st.value ?? "")} onChange={(e) => onSet(e.target.value)}>
        {items.map((it, i) => <option key={it} value={it}>{(st.labels || [])[i] || it}</option>)}
      </select>
    );
  }
  if (kind === "string") return <TextInput value={String(st.value ?? "")} onCommit={onSet} />;
  if (kind === "color") {
    const v = (Array.isArray(st.value) ? st.value : [0, 0, 0]) as number[];
    return <input type="color" className="spn-color" value={toHex(v)} onChange={(e) => onSet([...fromHex(e.target.value), ...v.slice(3)])} />;
  }
  if (kind === "vector") {
    const v = (Array.isArray(st.value) ? st.value : []) as number[];
    return (
      <div className="spn-vec">
        {v.map((x, i) => <NumInput key={i} value={x} onCommit={(n) => onSet(v.map((y, j) => (j === i ? n : y)))} />)}
      </div>
    );
  }
  if (kind === "ramp" || kind === "other") return <span className="spn-sub">{t(lang as any, "在 Houdini 里编辑", "Edit in Houdini")}</span>;
  return <Slider c={c} st={st} isInt={kind === "int"} onSet={onSet} />;
}

function Slider({ c, st, isInt, onSet }: { c: Control; st: Status; isInt: boolean; onSet: (v: unknown) => void }) {
  const value = Number(st.value ?? 0);
  const lo = c.min ?? st.min ?? 0;
  const hi = c.max ?? st.max ?? Math.max(1, value * 2);
  const step = c.step ?? (isInt ? 1 : (hi - lo) / 200 || 0.01);
  const [local, setLocal] = useState(value);
  const dragging = useRef(false);
  const last = useRef(0);
  useEffect(() => {
    if (!dragging.current) setLocal(value);
  }, [value]);
  const send = (n: number, force = false) => {
    const now = Date.now();
    if (force || now - last.current > 150) {
      last.current = now;
      onSet(isInt ? Math.round(n) : n);
    }
  };
  return (
    <div className="spn-slider">
      <input type="range" min={lo} max={hi} step={step} value={local}
        onPointerDown={() => { dragging.current = true; }}
        onChange={(e) => { const n = Number(e.target.value); setLocal(n); send(n); }}
        onPointerUp={(e) => { dragging.current = false; send(Number((e.target as HTMLInputElement).value), true); }} />
      <NumInput value={local} isInt={isInt} onCommit={(n) => { setLocal(n); onSet(n); }} />
    </div>
  );
}

function NumInput({ value, isInt, onCommit }: { value: number; isInt?: boolean; onCommit: (n: number) => void }) {
  const fmt = (n: number) => (isInt ? String(Math.round(n)) : String(Number(n.toFixed(4))));
  const [text, setText] = useState(fmt(value));
  useEffect(() => setText(fmt(value)), [value]);
  const commit = () => {
    const n = Number(text);
    if (Number.isFinite(n) && n !== value) onCommit(isInt ? Math.round(n) : n);
    else setText(fmt(value));
  };
  return <input className="spn-num" value={text} onChange={(e) => setText(e.target.value)} onBlur={commit}
    onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />;
}

function TextInput({ value, onCommit }: { value: string; onCommit: (v: string) => void }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return <input className="spn-text" value={text} onChange={(e) => setText(e.target.value)}
    onBlur={() => text !== value && onCommit(text)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />;
}

const toHex = (v: number[]) => "#" + v.slice(0, 3).map((x) => Math.round(Math.min(1, Math.max(0, Number(x) || 0)) * 255).toString(16).padStart(2, "0")).join("");
const fromHex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);

