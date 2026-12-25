// 模型选择器（Claude 式）：按供应商分组的模型列表 + 推理强度 + 刷新模型目录 + 管理供应商。
// 当前供应商用 modelItems()（含订阅账号项），其它供应商用 builtinProviderItems / customProviderItems
// 的目录，点选即 selectProviderModel(provider, model)。没配 Key / 没登录的供应商不列出（当前的除外）。
import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, ChevronRight, Gauge, RefreshCw, Search, SlidersHorizontal } from "lucide-react";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Popover, Spinner, cx } from "../ui";
import { act, openDialog, query } from "../sidebar/rpc";
import { openContextLimits } from "../settings/ContextLimits";

interface PItem { label?: string; name?: string; login?: string; val?: string; checked?: boolean; sep?: boolean; ready?: boolean }
interface Section { key: string; label: string; active: boolean; login?: string; models: PItem[] }

export function ModelPicker({ placement = "top-end" }: { placement?: "top-end" | "bottom-end" | "bottom-start" | "top-start" }) {
  const lang = useLang();
  const model = useCtl<string>("model") || "";
  const provider = useCtl<string>("provider") || "";
  const effort = useCtl<string>("reasoningEffort") || "";
  const effortLabel = useCtl<string>("reasoningEffortLabel") || "";
  const refreshing = !!useCtl<boolean>("modelsRefreshing");
  const updatedAt = useCtl<string>("modelsUpdatedAt") || "";
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [sections, setSections] = useState<Section[]>([]);
  const [hidden, setHidden] = useState(0);
  const [efforts, setEfforts] = useState<PItem[]>([]);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [q, setQ] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    Promise.all([
      query<PItem[]>("providerItems").catch(() => []),
      query<PItem[]>("modelItems").catch(() => []),
      query<any[]>("builtinProviderItems").catch(() => []),
      query<any[]>("customProviderItems").catch(() => []),
      query<PItem[]>("effortItems").catch(() => []),
    ]).then(([provs, cur, builtin, custom, eff]) => {
      if (!alive) return;
      const catalog = new Map<string, string[]>();
      (builtin || []).forEach((b: any) => catalog.set(b.key, (b.models || []).map((m: any) => (typeof m === "string" ? m : m?.name)).filter(Boolean)));
      (custom || []).forEach((c: any) => catalog.set("custom:" + c.id, (c.models || []).map((m: any) => m?.name).filter(Boolean)));
      const secs: Section[] = [];
      let skipped = 0;
      (provs || []).forEach((p) => {
        if (p.sep || !p.val) return;
        const isCur = p.val === provider || !!p.checked;
        // 没填 API Key / 没登录的供应商不列出来（在「管理供应商」里配置），当前的除外
        if (!isCur && p.ready === false) {
          skipped++;
          return;
        }
        const label = String(p.label || p.val);
        const models: PItem[] = isCur
          ? (cur || [])
          : (catalog.get(p.val) || []).map((m) => ({ label: m, val: m, checked: false }));
        secs.push({ key: p.val, label: p.name || label, active: isCur, login: p.login, models });
      });
      secs.sort((a, b) => Number(b.active) - Number(a.active));
      setSections(secs);
      setHidden(skipped);
      setEfforts(Array.isArray(eff) ? eff : []);
      setExpanded((e) => ({ ...e, [provider]: true }));
    });
    requestAnimationFrame(() => searchRef.current?.focus());
    return () => {
      alive = false;
    };
  }, [open, provider, model, effort, lang, refreshing]);

  const ql = q.trim().toLowerCase();
  const shown = useMemo(() => {
    if (!ql) return sections;
    return sections
      .map((s) => ({ ...s, models: s.models.filter((m) => !m.sep && String(m.label || "").toLowerCase().includes(ql)) }))
      .filter((s) => s.models.length || s.label.toLowerCase().includes(ql));
  }, [sections, ql]);

  const pick = (sec: Section, m: PItem) => {
    if (!m.val) return;
    setOpen(false);
    if (sec.active) act("setModel", m.val);
    else act("selectProviderModel", sec.key, m.val);
  };
  const effShort = effortLabel.includes("·") ? effortLabel.split("·").pop()!.trim() : effortLabel;

  return (
    <>
      <button className={cx("cp-pill", "cp-model", open && "is-open")}
        onClick={(e) => { setAnchor(e.currentTarget); setOpen((o) => !o); setQ(""); }}
        aria-label={t(lang, "选择模型", "Choose model")}>
        <span className="cp-model-name">{model || t(lang, "模型", "Model")}</span>
        {effShort && <span className="cp-model-eff">· {effShort}</span>}
        <ChevronDown className="cp-chev" />
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} placement={placement} className="mp">
        <label className="mp-search">
          <Search />
          <input ref={searchRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t(lang, "搜索模型…", "Search models…")}
            onKeyDown={(e) => e.key === "Escape" && (q ? (e.stopPropagation(), setQ("")) : setOpen(false))} />
        </label>
        <div className="mp-list">
          {shown.map((sec) => {
            const isOpen = !!ql || !!expanded[sec.key];
            return (
              <div key={sec.key} className="mp-sec">
                <button className={cx("mp-sec-head", sec.active && "is-active")}
                  onClick={() => setExpanded((e) => ({ ...e, [sec.key]: !e[sec.key] }))}>
                  {isOpen ? <ChevronDown /> : <ChevronRight />}
                  <span className="mp-sec-label">{sec.label}</span>
                  {sec.login && <span className="mp-badge">{sec.login === "out" ? t(lang, "未登录", "Signed out") : t(lang, "登录已失效", "Sign-in expired")}</span>}
                  {sec.active && <span className="mp-badge is-cur">{t(lang, "当前", "Current")}</span>}
                </button>
                {isOpen && (
                  <div className="mp-models">
                    {sec.models.length === 0 && <div className="mp-empty">{t(lang, "无可用模型", "No models")}</div>}
                    {sec.models.map((m, i) => m.sep ? <div key={"s" + i} className="ui-menu-sep" /> : (
                      <button key={(m.val || "") + i} className={cx("mp-model", m.checked && "is-checked", m.val?.startsWith("__") && "is-meta")}
                        onClick={() => pick(sec, m)}>
                        <span className="mp-model-name">{m.label}</span>
                        {m.checked && <Check />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {hidden > 0 && !ql && (
          <div className="mp-hidden">{t(lang, `另有 ${hidden} 个供应商还没配置 API Key 或登录，在「管理供应商」里设置后会出现在这里。`,
            `${hidden} more providers need an API key or sign-in. Set them up in Manage providers and they appear here.`)}</div>
        )}
        {efforts.length > 0 && (
          <div className={cx("mp-effort", efforts.length > 4 && "is-stacked")} title={t(lang, "强度越高，思考越充分，但更慢、更耗额度。", "Higher effort thinks more thoroughly but takes longer and uses more of your limits.")}>
            <span className="mp-effort-label">{t(lang, "思考强度", "Effort")}</span>
            <div className="mp-seg">
              {efforts.map((e) => (
                <button key={e.val} className={cx("mp-seg-btn", (e.checked || e.val === effort) && "is-on")}
                  title={e.label} onClick={() => act("setReasoningEffort", e.val)}>
                  {String(e.label || e.val).replace(/[（(].*$/, "").trim()}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="mp-foot">
          <button className="mp-foot-btn" disabled={refreshing} onClick={() => act("refreshModels")}>
            {refreshing ? <Spinner size={12} /> : <RefreshCw />}
            <span>{t(lang, "刷新模型列表", "Refresh models")}</span>
            {updatedAt && !refreshing && <span className="mp-foot-hint">{t(lang, "更新于 ", "Updated ")}{updatedAt}</span>}
          </button>
          {sections.some((s) => s.active && !s.key.startsWith("custom:")) && (
            <button className="mp-foot-btn" onClick={() => { setOpen(false); openContextLimits(); }}>
              <Gauge />
              <span>{t(lang, "修改上下文上限…", "Edit context limits…")}</span>
            </button>
          )}
          <button className="mp-foot-btn" onClick={() => { setOpen(false); openDialog("providers"); }}>
            <SlidersHorizontal />
            <span>{t(lang, "管理供应商…", "Manage providers…")}</span>
          </button>
        </div>
      </Popover>
    </>
  );
}
