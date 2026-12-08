// 场景面板：用户操控场景的主要入口。两个来源，连着哪个显示哪个，都连着时顶部切换：
//   Houdini  当前 .hip 里存的面板，控件绑定节点参数
//   Unreal   UE 工程 Config/HoudiniAgent/ScenePanels.json 里当前关卡能用的面板，控件绑定 actor / 组件属性、材质实例参数、
//            Niagara 用户参数等
// 两种写回方式：手动同步（默认：改动先暂存，点"同步"一次写回，一步撤销；改参数可能触发 Houdini 长时间 cook）
// 与自动更新（改了就写，短时间内的多次改动合并成一次）。软件里的改动经轮询同步回来；没连上时不轮询。
// 数据：refreshScenePanels(app) → scenePanelsData(JSON，带 app)；写操作的 Slot 见 scene_panel_mixin（第一个参数都是 app）。
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, ChevronDown, Crosshair, Lock, MoreHorizontal, Play, Plus, SlidersHorizontal, Undo2, Upload, X } from "lucide-react";
import { MenuButton, Popover, Switch, Tooltip, cx } from "../ui";
import { t, useLang, useSignal } from "../../hooks";
import { useCtl } from "../../store";
import { Empty } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";
import { focusNode } from "../markdown/links";

interface Control { id: string; label: string; help?: string; node: string; parm: string; type: string; min?: number; max?: number; step?: number }
interface Group { title: string; controls: Control[] }
interface Panel { id: string; title: string; description?: string; scope?: string[]; groups: Group[]; presets?: { name: string; values: Record<string, unknown> }[] }
interface Status {
  ok: boolean; reason?: string; kind?: string; value?: unknown; min?: number; max?: number;
  items?: string[]; labels?: string[]; disabled?: boolean; size?: number;
  driven?: "expression" | "animation"; driven_note?: string;
  ramp?: Ramp;
  axes?: string[]; target_name?: string;          // UE：分量名（Pitch / Yaw / Roll）、actor 的 label 或资产名
}
interface Ramp { color: boolean; keys: number[]; values: (number | number[])[]; basis: string[] }
type App = "houdini" | "unreal";
interface Data { app?: App; hip: string; panels: Panel[]; status: Record<string, Status> | null; error: string }
type Lang = ReturnType<typeof useLang>;

const POLL_MS = 2000;
const AUTO_DEBOUNCE_MS = 300;          // 自动更新：这段时间内的连续改动合并成一次写入
const AXES = ["X", "Y", "Z", "W"];
const MODE_KEY = "hagent.scenePanels.syncMode";
const APP_KEY = "hagent.scenePanels.app";
const UE_LINK = "unreal/";             // 回复里的 UE 面板链接：hagent://panel/unreal/<id>
type SyncMode = "manual" | "auto";
type Pending = Record<string, Record<string, unknown>>;   // "app:面板 id" → {控件 id: 值}
const APP_NAME: Record<App, string> = { houdini: "Houdini", unreal: "UE" };

export function ScenePanelsTab({ focus }: { focus?: { id: string; n: number } }) {
  const lang = useLang();
  const houdiniOn = !!useCtl<boolean>("houdiniConnected");
  const ueOn = (useCtl<{ id: string }[]>("connectedApps") || []).some((a) => a && a.id === "unreal");
  const [picked, setPicked] = useState<App>(() => (localStorage.getItem(APP_KEY) === "unreal" ? "unreal" : "houdini"));
  // 只连着一个就显示它；都连着（或都没连）时按用户上次选的
  const app: App = houdiniOn && !ueOn ? "houdini" : ueOn && !houdiniOn ? "unreal" : picked;
  const connected = app === "unreal" ? ueOn : houdiniOn;
  const [all, setAll] = useState<Record<App, Data | null>>({ houdini: null, unreal: null });
  const data = all[app];
  const [sel, setSel] = useState("");
  const [presetName, setPresetName] = useState<string | null>(null);
  const [mode, setModeState] = useState<SyncMode>(() => (localStorage.getItem(MODE_KEY) === "auto" ? "auto" : "manual"));
  const [pending, setPending] = useState<Pending>({});
  const pendingRef = useRef<Pending>({});
  pendingRef.current = pending;
  const autoQueue = useRef<{ app: App; panel: string; values: Record<string, unknown>; timer: number } | null>(null);
  const editing = useRef(0);          // 用户正在操作时不让轮询结果覆盖控件

  const pick = (a: App) => {
    localStorage.setItem(APP_KEY, a);
    setPicked(a);
  };
  const refresh = () => rpc("refreshScenePanels", app).catch(() => {});
  useSignal("scenePanelsData", (json: string) => {
    try {
      const d = JSON.parse(json) as Data;
      const from: App = d.app === "unreal" ? "unreal" : "houdini";
      setAll((all) => {
        const prev = all[from];
        const next = d.status === null && prev ? { ...d, status: prev.status } : d;
        // 还没同步的改动继续显示用户改的值，不被软件里读回的旧值盖掉
        const local = Object.assign({}, ...Object.entries(pendingRef.current)
          .filter(([k]) => k.startsWith(from + ":")).map(([, v]) => v)) as Record<string, unknown>;
        if (!next.status || !Object.keys(local).length) return { ...all, [from]: next };
        const status = { ...next.status };
        for (const [k, v] of Object.entries(local)) if (status[k]) status[k] = { ...status[k], value: v };
        return { ...all, [from]: { ...next, status } };
      });
    } catch {
      /* ignore */
    }
  });
  useSignal("houdiniInstancesChanged", () => { if (app === "houdini") refresh(); });
  useEffect(() => {
    if (!connected) return;         // 没连上：直接显示未连接，不去问、不轮询
    refresh();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible" && Date.now() - editing.current > 1500) refresh();
    }, POLL_MS);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected, app]);

  const flushAuto = () => {
    const q = autoQueue.current;
    if (!q) return;
    window.clearTimeout(q.timer);
    autoQueue.current = null;
    rpc("setScenePanelValues", q.app, q.panel, JSON.stringify(q.values)).catch(() => {});
  };
  useEffect(() => flushAuto, []);
  const setMode = (m: SyncMode) => {
    localStorage.setItem(MODE_KEY, m);
    setModeState(m);
  };
  const key = (panelId: string) => `${app}:${panelId}`;
  const sync = (panelId: string) => {
    const values = pendingRef.current[key(panelId)];
    if (values && Object.keys(values).length) rpc("setScenePanelValues", app, panelId, JSON.stringify(values)).catch(() => {});
    setPending((p) => { const n = { ...p }; delete n[key(panelId)]; return n; });
  };
  const discard = (panelId: string) => {
    setPending((p) => { const n = { ...p }; delete n[key(panelId)]; return n; });
    refresh();
  };

  const panels = data?.panels || [];
  // 回复里的面板链接：按 id 或标题选中对应面板（UE 面板的链接带 unreal/ 前缀；面板数据晚到时也会再选一次）
  const focusApp: App = (focus?.id || "").startsWith(UE_LINK) ? "unreal" : "houdini";
  useEffect(() => {
    if (focus?.id && focusApp !== picked) pick(focusApp);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.n]);
  useEffect(() => {
    const want = (focus?.id || "").replace(UE_LINK, "").trim().toLowerCase();
    if (!want || focusApp !== app) return;
    const hit = panels.find((p) => p.id.toLowerCase() === want || p.title.trim().toLowerCase() === want);
    if (hit) setSel(hit.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.n, panels.length, app]);
  const panel = panels.find((p) => p.id === sel) || panels[0];
  const status = data?.status || {};
  const switcher = houdiniOn && ueOn ? (
    <div className="spn-seg spn-apps" role="radiogroup" aria-label={t(lang, "面板来源", "Panel source")}>
      {(["houdini", "unreal"] as App[]).map((a) => (
        <button key={a} role="radio" aria-checked={app === a} className={cx(app === a && "is-on")}
          onClick={() => pick(a)}>{a === "unreal" ? "Unreal" : "Houdini"}</button>
      ))}
    </div>
  ) : null;
  const shell = (body: React.ReactNode) => <div className="spn">{switcher}{body}</div>;

  if (!connected || (data && !data.hip && data.error)) {
    return shell(app === "unreal"
      ? <Empty icon={<SlidersHorizontal />} title={data?.error && connected ? data.error : t(lang, "未连接 UE", "Unreal not connected")}
        desc={t(lang, "连接 UE 编辑器后，这里显示当前关卡的控制面板。", "Connect the Unreal Editor to see the panels for the open level.")} />
      : <Empty icon={<SlidersHorizontal />} title={t(lang, "未连接 Houdini", "Houdini not connected")}
        desc={t(lang, "连接 Houdini 并打开场景后，这里显示这个场景的控制面板。", "Connect Houdini and open a scene to see its panels.")} />);
  }
  if (!data) return shell(<Empty title={t(lang, "正在读取场景面板…", "Loading scene panels…")} />);
  if (!panel) {
    return shell(app === "unreal"
      ? <Empty icon={<SlidersHorizontal />} title={t(lang, "这个关卡还没有控制面板", "No panels for this level")}
        desc={t(lang, "跟 Agent 说「给这个关卡做个控制面板」，它会把灯光、材质、特效的关键参数整理成滑块和开关，不用在细节面板里翻。",
          "Ask the agent to “make a control panel for this level”: it gathers the key light, material and effect settings into sliders and toggles.")} />
      : <Empty icon={<SlidersHorizontal />} title={t(lang, "这个场景还没有控制面板", "No panels in this scene")}
        desc={t(lang, "跟 Agent 说「给这个场景做个控制面板」，它会把关键参数整理成滑块和开关，不用在节点里翻参数。",
          "Ask the agent to “make a control panel for this scene”: it gathers the key parameters into sliders and toggles.")} />);
  }

  const set = (c: Control, v: unknown) => {
    editing.current = Date.now();
    setAll((all) => {
      const d = all[app];
      return d ? { ...all, [app]: { ...d, status: { ...(d.status || {}), [c.id]: { ...(d.status?.[c.id] || { ok: true }), value: v } } } } : all;
    });
    if (mode === "manual") {
      const k = key(panel.id);
      setPending((p) => ({ ...p, [k]: { ...(p[k] || {}), [c.id]: v } }));
      return;
    }
    const q = autoQueue.current;
    if (q && (q.panel !== panel.id || q.app !== app)) flushAuto();
    const cur = autoQueue.current || { app, panel: panel.id, values: {}, timer: 0 };
    window.clearTimeout(cur.timer);
    cur.values[c.id] = v;
    cur.timer = window.setTimeout(flushAuto, AUTO_DEBOUNCE_MS);
    autoQueue.current = cur;
  };
  const mine = pending[key(panel.id)] || {};
  const where = APP_NAME[app];
  const nPending = Object.keys(mine).length;
  const savePreset = () => {
    if (presetName && presetName.trim()) rpc("saveScenePanelPreset", app, panel.id, presetName.trim()).catch(() => {});
    setPresetName(null);
  };

  return (
    <div className="spn">
      {switcher}
      <header className="spn-head">
        {panels.length > 1 ? (
          <div className="spn-tabs" role="tablist">
            {panels.map((p) => (
              <button key={p.id} role="tab" aria-selected={p.id === panel.id} className={cx("spn-tab", p.id === panel.id && "is-on")}
                onClick={() => setSel(p.id)}>{p.title}</button>
            ))}
          </div>
        ) : <h3 className="spn-title">{panel.title}</h3>}
        <MenuButton placement="bottom-end" trigger={({ onClick, ref }) => (
          <button ref={ref} className="spn-icon" aria-label={t(lang, "面板操作", "Panel actions")} onClick={onClick}><MoreHorizontal size={15} /></button>
        )} items={[{ key: "del", danger: true, label: t(lang, "删除这个面板（参数保持不变）", "Delete this panel (parameters stay)"),
          onSelect: () => { rpc("deleteScenePanel", app, panel.id).catch(() => {}); } }]} />
      </header>
      {panel.description && <p className="spn-desc">{panel.description}</p>}
      <div className="spn-sync">
        <div className="spn-seg" role="radiogroup" aria-label={t(lang, `写回 ${where} 的方式`, `How changes reach ${where}`)}>
          <Tooltip label={app === "unreal"
            ? t(lang, "改动先暂存，点「同步」一次写回 UE（一步撤销）", "Changes wait until you press Sync, then go to Unreal as one undo step")
            : t(lang, "改动先暂存，点「同步」一次写回 Houdini（避免每拖一下都触发长时间 cook）",
              "Changes wait until you press Sync (avoids a long cook on every drag)")}>
            <button role="radio" aria-checked={mode === "manual"} className={cx(mode === "manual" && "is-on")}
              onClick={() => setMode("manual")}>{t(lang, "手动同步", "Manual sync")}</button>
          </Tooltip>
          <Tooltip label={t(lang, `改了就写回 ${where}`, `Write to ${where} as you change`)}>
            <button role="radio" aria-checked={mode === "auto"} className={cx(mode === "auto" && "is-on")}
              onClick={() => { if (nPending) sync(panel.id); setMode("auto"); }}>{t(lang, "自动更新", "Auto update")}</button>
          </Tooltip>
        </div>
        {nPending > 0 && (
          <div className="spn-sync-bar">
            <span>{t(lang, `${nPending} 项未同步`, `${nPending} unsynced`)}</span>
            <button className="spn-link" onClick={() => discard(panel.id)}><Undo2 size={12} />{t(lang, "放弃", "Discard")}</button>
            <button className="spn-sync-btn" onClick={() => sync(panel.id)}><Upload size={12} />{t(lang, "同步", "Sync")}</button>
          </div>
        )}
      </div>
      {data.error && <div className="spn-alert"><AlertTriangle size={13} /><span>{data.error}</span></div>}

      <div className="spn-presets">
        {(panel.presets || []).map((p) => (
          <span key={p.name} className="spn-chip">
            <button className="spn-chip-main" onClick={() => rpc("applyScenePanelPreset", app, panel.id, p.name).catch(() => {})}>{p.name}</button>
            <button className="spn-chip-x" aria-label={t(lang, "删除预设", "Delete preset")}
              onClick={() => rpc("deleteScenePanelPreset", app, panel.id, p.name).catch(() => {})}><X size={11} /></button>
          </span>
        ))}
        {presetName === null ? (
          <Tooltip label={t(lang, "把现在的值存成预设", "Save the current values as a preset")}>
            <button className="spn-chip spn-chip-add" onClick={() => setPresetName("")}><Plus size={12} />{t(lang, "预设", "Preset")}</button>
          </Tooltip>
        ) : (
          <form className="spn-chip spn-chip-edit" onSubmit={(e) => { e.preventDefault(); savePreset(); }}>
            <input autoFocus value={presetName} placeholder={t(lang, "预设名", "Preset name")}
              onChange={(e) => setPresetName(e.target.value)} onBlur={() => (presetName.trim() ? savePreset() : setPresetName(null))}
              onKeyDown={(e) => e.key === "Escape" && setPresetName(null)} />
            <button type="submit" aria-label={t(lang, "保存", "Save")}><Check size={12} /></button>
          </form>
        )}
      </div>

      {panel.groups.map((g) => (
        <section key={g.title} className="spn-group">
          <h4 className="spn-group-title">{g.title}</h4>
          <div className="spn-card">
            {g.controls.map((c) => (
              <ControlRow key={c.id} c={c} st={status[c.id]} lang={lang} app={app} pending={c.id in mine} onSet={(v) => set(c, v)}
                onPress={() => rpc("pressScenePanelButton", app, panel.id, c.id).catch(() => {})}
                onRemove={() => rpc("removeScenePanelControl", app, panel.id, c.id).catch(() => {})} />
            ))}
          </div>
        </section>
      ))}
      {data.hip && <footer className="spn-foot">{data.hip.split(/[\\/]/).pop()}</footer>}
    </div>
  );
}

/* ---------------- 一行控件 ---------------- */

function ControlRow({ c, st, lang, app, pending, onSet, onPress, onRemove }: {
  c: Control; st?: Status; lang: Lang; app: App; pending?: boolean; onSet: (v: unknown) => void; onPress: () => void; onRemove: () => void;
}) {
  const kind = c.type !== "auto" ? c.type : st?.kind || "float";
  const where = `${st?.target_name || c.node} · ${c.parm}`;
  if (st && !st.ok) {
    return (
      <div className="spn-row is-broken">
        <div className="spn-line">
          <Tooltip label={where}><span className="spn-label">{c.label}</span></Tooltip>
          <button className="spn-link" onClick={onRemove}>{t(lang, "移除", "Remove")}</button>
        </div>
        <div className="spn-help spn-warn"><AlertTriangle size={11} />{st.reason} · {where}</div>
      </div>
    );
  }
  if (kind === "button") {
    return (
      <div className="spn-row">
        <Tooltip label={where}><button className="spn-action" onClick={onPress} disabled={!st || st.disabled}><Play size={12} />{c.label}</button></Tooltip>
        {c.help && <div className="spn-help">{c.help}</div>}
      </div>
    );
  }
  if (st?.driven) {
    return (
      <div className="spn-row is-driven">
        <div className="spn-line">
          <Tooltip label={where}><span className="spn-label">{c.label}</span></Tooltip>
          <span className="spn-readonly">{fmtValue(st.value)}</span>
        </div>
        <div className="spn-help"><Lock size={11} />{st.driven === "expression"
          ? t(lang, "由表达式驱动：", "Driven by an expression: ") + (st.driven_note || "")
          : t(lang, "有关键帧动画（", "Animated (") + (st.driven_note || "") + t(lang, "），在 Houdini 里改", "); edit it in Houdini")}</div>
      </div>
    );
  }
  const inline = kind === "toggle" || kind === "color";
  return (
    <div className={cx("spn-row", st?.disabled && "is-disabled", pending && "is-pending")}>
      <div className="spn-line">
        <Tooltip label={where}><span className="spn-label">{c.label}</span></Tooltip>
        {st && inline && <Widget kind={kind} c={c} st={st} lang={lang} app={app} onSet={onSet} />}
        {st && (kind === "float" || kind === "int") && <ValueField st={st} isInt={kind === "int"} onSet={onSet} />}
        {!st && <span className="spn-help">…</span>}
      </div>
      {c.help && <div className="spn-help">{c.help}</div>}
      {st && !inline && <div className="spn-body"><Widget kind={kind} c={c} st={st} lang={lang} app={app} onSet={onSet} /></div>}
    </div>
  );
}

function Widget({ kind, c, st, lang, app, onSet }: { kind: string; c: Control; st: Status; lang: Lang; app: App; onSet: (v: unknown) => void }) {
  if (kind === "toggle") return <Switch checked={!!st.value} onChange={(v: boolean) => onSet(v ? 1 : 0)} label={c.label} />;
  if (kind === "color") return <ColorField value={(Array.isArray(st.value) ? st.value : [0, 0, 0]) as number[]} onSet={onSet} />;
  if (kind === "menu") {
    const items = st.items || [];
    const label = (i: number) => (st.labels || [])[i] || items[i];
    if (items.length > 0 && items.length <= 4 && items.every((_, i) => String(label(i)).length <= 10)) {
      return (
        <div className="spn-seg" role="radiogroup">
          {items.map((it, i) => (
            <button key={it} role="radio" aria-checked={st.value === it} className={cx(st.value === it && "is-on")}
              onClick={() => onSet(it)}>{label(i)}</button>
          ))}
        </div>
      );
    }
    const cur = items.indexOf(String(st.value ?? ""));
    return (
      <MenuButton placement="bottom-start" trigger={({ onClick, ref, open }) => (
        <button ref={ref} className={cx("spn-dropdown", open && "is-open")} onClick={onClick}>
          <span>{cur >= 0 ? label(cur) : String(st.value ?? "")}</span><ChevronDown size={14} />
        </button>
      )} items={items.map((it, i) => ({ key: it, label: label(i), checked: it === st.value, onSelect: () => onSet(it) }))} />
    );
  }
  if (kind === "string") return <TextField value={String(st.value ?? "")} onCommit={onSet} />;
  if (kind === "file" || kind === "asset") return <TextField mono value={String(st.value ?? "")} onCommit={onSet} />;
  if (kind === "node") {
    const v = String(st.value ?? "");
    return (
      <div className="spn-path">
        <TextField mono value={v} onCommit={onSet} />
        <button className="spn-icon" disabled={!v} aria-label={t(lang, "在 Houdini 中定位", "Show in Houdini")}
          onClick={() => focusNode(v.split(/\s+/)[0])}><Crosshair size={14} /></button>
      </div>
    );
  }
  if (kind === "ramp" && st.ramp) return <RampEditor ramp={st.ramp} lang={lang} onSet={onSet} />;
  if (kind === "vector") {
    const v = (Array.isArray(st.value) ? st.value : []) as number[];
    return (
      <div className="spn-vec">
        {v.map((x, i) => (
          <label key={i} className="spn-axis">
            <span>{st.axes?.[i] || AXES[i] || i + 1}</span>
            <NumberText value={x} onCommit={(n) => onSet(v.map((y, j) => (j === i ? n : y)))} />
          </label>
        ))}
      </div>
    );
  }
  if (kind === "ramp" || kind === "other") {
    return <span className="spn-help">{app === "unreal" ? t(lang, "在 UE 里编辑", "Edit in Unreal") : t(lang, "在 Houdini 里编辑", "Edit in Houdini")}</span>;
  }
  return <SliderTrack c={c} st={st} isInt={kind === "int"} onSet={onSet} />;
}

/* ---------------- 数值：标题行右侧的数值 + 下方的滑轨 ---------------- */

const range = (c: Control, st: Status, value: number) => {
  const lo = c.min ?? st.min ?? 0;
  let hi = c.max ?? st.max ?? Math.max(1, value * 2);
  if (hi <= lo) hi = lo + 1;
  return [lo, hi] as const;
};

function ValueField({ st, isInt, onSet }: { st: Status; isInt: boolean; onSet: (v: unknown) => void }) {
  return <NumberText className="spn-value" value={Number(st.value ?? 0)} isInt={isInt} onCommit={(n) => onSet(n)} />;
}

function SliderTrack({ c, st, isInt, onSet }: { c: Control; st: Status; isInt: boolean; onSet: (v: unknown) => void }) {
  const value = Number(st.value ?? 0);
  const [lo, hi] = range(c, st, value);
  const step = c.step ?? (isInt ? 1 : (hi - lo) / 500);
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
  const pct = Math.min(100, Math.max(0, ((local - lo) / (hi - lo)) * 100));
  return (
    <input className="spn-range" type="range" min={lo} max={hi} step={step} value={local}
      style={{ "--pct": `${pct}%` } as React.CSSProperties}
      onPointerDown={() => { dragging.current = true; }}
      onChange={(e) => { const n = Number(e.target.value); setLocal(n); send(n); }}
      onPointerUp={(e) => { dragging.current = false; send(Number((e.target as HTMLInputElement).value), true); }} />
  );
}

function NumberText({ value, isInt, onCommit, className }: { value: number; isInt?: boolean; onCommit: (n: number) => void; className?: string }) {
  const fmt = (n: number) => (isInt ? String(Math.round(n)) : String(Number(n.toFixed(3))));
  const [text, setText] = useState(fmt(value));
  const [focus, setFocus] = useState(false);
  useEffect(() => {
    if (!focus) setText(fmt(value));
  }, [value, focus]);
  const commit = () => {
    setFocus(false);
    const n = Number(text);
    if (text.trim() !== "" && Number.isFinite(n) && n !== value) onCommit(isInt ? Math.round(n) : n);
    else setText(fmt(value));
  };
  return <input className={cx("spn-num", className)} inputMode="decimal" value={text} onFocus={(e) => { setFocus(true); e.target.select(); }}
    onChange={(e) => setText(e.target.value)} onBlur={commit}
    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") { setText(fmt(value)); (e.target as HTMLInputElement).blur(); } }} />;
}

function TextField({ value, onCommit, mono }: { value: string; onCommit: (v: string) => void; mono?: boolean }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return <input className={cx("spn-text", mono && "is-mono")} value={text} spellCheck={false} onChange={(e) => setText(e.target.value)}
    onBlur={() => text !== value && onCommit(text)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />;
}

function ColorField({ value, onSet }: { value: number[]; onSet: (v: unknown) => void }) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const hex = toHex(value);
  const close = useCallback(() => setOpen(false), []);
  return (
    <>
      <button ref={setAnchor} className={cx("spn-color", open && "is-open")} onClick={() => setOpen((o) => !o)}>
        <span className="spn-swatch" style={{ background: hex }} />
        <span className="spn-hex">{hex.toUpperCase()}</span>
      </button>
      <Popover open={open} onClose={close} anchor={anchor} placement="bottom-end" className="spn-picker-pop">
        <ColorPicker rgb={value.slice(0, 3)} onChange={(rgb) => onSet([...rgb, ...value.slice(3)])} />
      </Popover>
    </>
  );
}

/** 饱和度 / 明度方块 + 色相条 + 十六进制 / RGB 输入；拖动中节流写回，松手时再写一次。 */
function ColorPicker({ rgb, onChange }: { rgb: number[]; onChange: (rgb: number[], done: boolean) => void }) {
  const [hsv, setHsv] = useState(() => rgbToHsv(rgb));
  const last = useRef(0);
  const dragging = useRef(false);
  useEffect(() => {
    if (!dragging.current) setHsv(rgbToHsv(rgb));
  }, [rgb.join(",")]);
  const emit = (next: [number, number, number], done = false) => {
    setHsv(next);
    const now = Date.now();
    if (done || now - last.current > 120) {
      last.current = now;
      onChange(hsvToRgb(next), done);
    }
  };
  const drag = (e: React.PointerEvent<HTMLDivElement>, fn: (x: number, y: number) => [number, number, number]) => {
    const el = e.currentTarget;
    const r = el.getBoundingClientRect();
    const at = (ev: { clientX: number; clientY: number }) =>
      fn(Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height)));
    dragging.current = true;
    el.setPointerCapture(e.pointerId);
    emit(at(e));
    const move = (ev: PointerEvent) => emit(at(ev));
    const up = (ev: PointerEvent) => {
      dragging.current = false;
      emit(at(ev), true);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
  };
  const [h, sv, v] = hsv;
  const cur = hsvToRgb(hsv);
  const hex = toHex(cur);
  return (
    <div className="spn-picker">
      <div className="spn-sv" style={{ background: `hsl(${h * 360}, 100%, 50%)` }}
        onPointerDown={(e) => drag(e, (x, y) => [h, x, 1 - y])}>
        <i className="spn-sv-dot" style={{ left: `${sv * 100}%`, top: `${(1 - v) * 100}%`, background: hex }} />
      </div>
      <div className="spn-hue" onPointerDown={(e) => drag(e, (x) => [x, sv, v])}>
        <i className="spn-hue-dot" style={{ left: `${h * 100}%`, background: `hsl(${h * 360}, 100%, 50%)` }} />
      </div>
      <div className="spn-picker-fields">
        <span className="spn-swatch is-lg" style={{ background: hex }} />
        <HexInput value={hex} onCommit={(x) => { const c = fromHex(x); emit(rgbToHsv(c), true); }} />
        {cur.map((c, i) => (
          <label key={i} className="spn-rgb">
            <NumberText isInt value={Math.round(c * 255)} onCommit={(n) => {
              const next = cur.slice();
              next[i] = Math.min(255, Math.max(0, n)) / 255;
              emit(rgbToHsv(next), true);
            }} />
            <span>{"RGB"[i]}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

function HexInput({ value, onCommit }: { value: string; onCommit: (hex: string) => void }) {
  const [text, setText] = useState(value.toUpperCase());
  useEffect(() => setText(value.toUpperCase()), [value]);
  const commit = () => {
    const m = text.trim().replace(/^#?/, "#");
    if (/^#[0-9a-fA-F]{6}$/.test(m)) onCommit(m.toLowerCase());
    else setText(value.toUpperCase());
  };
  return <input className="spn-num spn-hex-input" value={text} spellCheck={false} onChange={(e) => setText(e.target.value)} onBlur={commit}
    onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />;
}

const rgbToHsv = ([r, g, b]: number[]): [number, number, number] => {
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [((h / 6) + 1) % 1, mx ? d / mx : 0, mx];
};
const hsvToRgb = ([h, s, v]: number[]) => {
  const f = (n: number) => {
    const k = (n + h * 6) % 6;
    return v - v * s * Math.max(0, Math.min(k, 4 - k, 1));
  };
  return [f(5), f(3), f(1)];
};

const toHex = (v: number[]) => "#" + v.slice(0, 3).map((x) => Math.round(Math.min(1, Math.max(0, Number(x) || 0)) * 255).toString(16).padStart(2, "0")).join("");
const fromHex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);

const fmtValue = (v: unknown) => (Array.isArray(v) ? v.map((x) => fmtNum(x)).join(", ") : typeof v === "number" ? fmtNum(v) : String(v ?? ""));
const fmtNum = (x: unknown) => (typeof x === "number" ? String(Number(x.toFixed(3))) : String(x));

/* ---------------- Ramp：预览条 + 关键点列表（位置 / 值），改动整条写回 ---------------- */

function RampEditor({ ramp, lang, onSet }: { ramp: Ramp; lang: Lang; onSet: (v: unknown) => void }) {
  const pts = ramp.keys.map((k, i) => ({ k, v: ramp.values[i] })).sort((a, b) => a.k - b.k);
  const commit = (next: { k: number; v: number | number[] }[]) => {
    const sorted = [...next].sort((a, b) => a.k - b.k);
    onSet({ keys: sorted.map((p) => p.k), values: sorted.map((p) => p.v), basis: sorted.map((_, i) => ramp.basis[i] || ramp.basis[0] || "Linear") });
  };
  const sample = (k: number): number | number[] => {
    const right = pts.findIndex((p) => p.k >= k);
    if (right <= 0) return pts[Math.max(0, right)]?.v ?? (ramp.color ? [0.5, 0.5, 0.5] : 0.5);
    const a = pts[right - 1], b = pts[right];
    const f = (k - a.k) / (b.k - a.k || 1);
    return Array.isArray(a.v) ? a.v.map((x, i) => x + ((b.v as number[])[i] - x) * f) : (a.v as number) + ((b.v as number) - (a.v as number)) * f;
  };
  return (
    <div className="spn-ramp">
      {ramp.color ? (
        <div className="spn-ramp-bar" style={{ background: `linear-gradient(to right, ${pts.map((p) => `${toHex(p.v as number[])} ${p.k * 100}%`).join(", ")})` }} />
      ) : (
        <svg className="spn-ramp-curve" viewBox="0 0 100 40" preserveAspectRatio="none">
          <polyline points={pts.map((p) => `${p.k * 100},${40 - Math.min(1, Math.max(0, p.v as number)) * 36 - 2}`).join(" ")} />
        </svg>
      )}
      <div className="spn-ramp-pts">
        {pts.map((p, i) => (
          <div key={i} className="spn-ramp-pt">
            <NumberText value={p.k} onCommit={(n) => commit(pts.map((q, j) => (j === i ? { ...q, k: Math.min(1, Math.max(0, n)) } : q)))} />
            {ramp.color
              ? <ColorField value={p.v as number[]} onSet={(v) => commit(pts.map((q, j) => (j === i ? { ...q, v: v as number[] } : q)))} />
              : <NumberText value={p.v as number} onCommit={(n) => commit(pts.map((q, j) => (j === i ? { ...q, v: n } : q)))} />}
            <button className="spn-icon" disabled={pts.length <= 2} aria-label={t(lang, "删除关键点", "Remove point")}
              onClick={() => commit(pts.filter((_, j) => j !== i))}><X size={12} /></button>
          </div>
        ))}
        <button className="spn-link spn-ramp-add" onClick={() => {
          const gaps = pts.slice(1).map((p, i) => ({ at: (p.k + pts[i].k) / 2, w: p.k - pts[i].k }));
          const at = gaps.length ? gaps.reduce((a, b) => (b.w > a.w ? b : a)).at : 0.5;
          commit([...pts, { k: at, v: sample(at) }]);
        }}><Plus size={11} />{t(lang, "加关键点", "Add point")}</button>
      </div>
    </div>
  );
}
