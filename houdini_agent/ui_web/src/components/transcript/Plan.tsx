// 计划卡（plan 行）+ 生成中的计划流（planstream 块）+ DAG 视图。
import { memo, useMemo, useState } from "react";
import { Check, ChevronRight, GitBranch, ListOrdered, Pencil, Sparkles, X } from "lucide-react";
import { call, mockMode } from "../../bridge";
import { t, useLang, useSignal } from "../../hooks";
import { Button, Spinner, cx, pushToast } from "../ui";

type Step = {
  id?: string; label?: string; title?: string; state?: string; risk?: string; detail?: string; description?: string;
  sub_steps?: string[]; tools?: string[]; expected_result?: string; depends_on?: string[]; phase?: string; result_summary?: string;
};
type Arch = { nodes?: any[]; connections?: any[]; groups?: any[] };

/* ---------------- DAG ---------------- */

const NW = 156, NH = 46, HG = 30, VG = 30, PAD = 20;

function buildGraph(arch: Arch | undefined, steps: Step[]) {
  let a = arch || {};
  const fromSteps = !a.nodes || a.nodes.length === 0;
  if (fromSteps) {
    const nodes: any[] = [];
    const conns: any[] = [];
    let hasDeps = false;
    steps.forEach((s, i) => {
      const sid = s.id || `step-${i + 1}`;
      nodes.push({ id: sid, label: s.title || s.label || sid, type: "other", params: (s.tools || []).slice(0, 2).join(", "), state: s.state });
      for (const d of s.depends_on || []) {
        hasDeps = true;
        conns.push({ from: d, to: sid });
      }
    });
    if (!hasDeps) for (let j = 0; j < nodes.length - 1; j++) conns.push({ from: nodes[j].id, to: nodes[j + 1].id });
    a = { nodes, connections: conns, groups: [] };
  }
  const stepState: Record<string, string> = {};
  steps.forEach((s, i) => (stepState[s.id || `step-${i + 1}`] = s.state || ""));
  const map: Record<string, any> = {};
  const nodes: any[] = [];
  (a.nodes || []).forEach((rn: any, i: number) => {
    const id = String(rn?.id || rn?.name || `node-${i}`);
    if (map[id]) return;
    const n = { id, label: String(rn?.label || id), type: String(rn?.type || "other").toLowerCase(), params: String(rn?.params || ""),
      isNew: rn?.is_new !== false, state: rn?.state || stepState[id] || "", x: 0, y: 0 };
    map[id] = n;
    nodes.push(n);
  });
  const parents: Record<string, string[]> = {};
  nodes.forEach((n) => (parents[n.id] = []));
  const conns: { from: string; to: string; label: string }[] = [];
  for (const c of a.connections || []) {
    const f = String(c?.from || ""), to = String(c?.to || "");
    if (map[f] && map[to]) {
      conns.push({ from: f, to, label: String(c?.label || "") });
      parents[to].push(f);
    }
  }
  const depth: Record<string, number> = {};
  const depthOf = (id: string, seen: Set<string>): number => {
    if (depth[id] !== undefined) return depth[id];
    if (seen.has(id)) return (depth[id] = 0);
    seen.add(id);
    const ps = parents[id] || [];
    return (depth[id] = ps.length ? Math.max(...ps.map((p) => depthOf(p, seen) + 1)) : 0);
  };
  const layers: any[][] = [];
  for (const n of nodes) {
    const d = depthOf(n.id, new Set());
    (layers[d] ||= []).push(n);
  }
  const maxLayer = Math.max(1, ...layers.map((l) => l?.length || 0));
  const w = maxLayer * NW + (maxLayer - 1) * HG + PAD * 2;
  layers.forEach((layer, d) => {
    if (!layer) return;
    const lw = layer.length * NW + (layer.length - 1) * HG;
    const x0 = PAD + (w - PAD * 2 - lw) / 2;
    layer.forEach((n, i) => {
      n.x = x0 + i * (NW + HG);
      n.y = PAD + d * (NH + VG) + 10;
    });
  });
  const groups: any[] = [];
  for (const g of a.groups || []) {
    const ids: string[] = g?.node_ids || [];
    const ns = ids.map((i) => map[i]).filter(Boolean);
    if (!ns.length) continue;
    const minX = Math.min(...ns.map((n) => n.x)), minY = Math.min(...ns.map((n) => n.y));
    const maxX = Math.max(...ns.map((n) => n.x + NW)), maxY = Math.max(...ns.map((n) => n.y + NH));
    groups.push({ name: String(g.name || ""), x: minX - 10, y: minY - 22, w: maxX - minX + 20, h: maxY - minY + 32 });
  }
  const h = Math.max(90, PAD * 2 + 10 + layers.length * NH + Math.max(0, layers.length - 1) * VG);
  return { nodes, conns, groups, w, h, map };
}

export const PlanDag = memo(function PlanDag({ arch, steps, streaming }: { arch?: Arch; steps: Step[]; streaming?: boolean }) {
  const g = useMemo(() => buildGraph(arch, steps), [arch, steps]);
  if (!g.nodes.length) return null;
  return (
    <div className="dag-scroll">
      <div className={cx("dag", streaming && "is-streaming")} style={{ width: g.w, height: g.h }}>
        <svg width={g.w} height={g.h} className="dag-edges" aria-hidden>
          <defs>
            <marker id="dag-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L8,4 L0,8 z" className="dag-arrow" />
            </marker>
          </defs>
          {g.groups.map((gr, i) => (
            <g key={"g" + i}>
              <rect x={gr.x} y={gr.y} width={gr.w} height={gr.h} rx={10} className="dag-group" />
              <text x={gr.x + 10} y={gr.y + 14} className="dag-group-label">{gr.name}</text>
            </g>
          ))}
          {g.conns.map((c, i) => {
            const a = g.map[c.from], b = g.map[c.to];
            const x1 = a.x + NW / 2, y1 = a.y + NH, x2 = b.x + NW / 2, y2 = b.y - 2;
            const my = (y1 + y2) / 2;
            return <path key={i} d={`M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}`} className="dag-edge" markerEnd="url(#dag-arrow)" />;
          })}
        </svg>
        {g.nodes.map((n) => (
          <div key={n.id} className={cx("dag-node", `dag-t-${n.type}`, n.state && `is-${n.state}`, !n.isNew && "is-existing")}
            style={{ left: n.x, top: n.y, width: NW, height: NH }} title={n.params ? `${n.label}\n${n.params}` : n.label}>
            <span className="dag-node-label">{n.label}</span>
            <span className="dag-node-sub">{n.type !== "other" ? n.type.toUpperCase() : ""}{n.params ? (n.type !== "other" ? " · " : "") + n.params : ""}</span>
          </div>
        ))}
      </div>
    </div>
  );
});

/* ---------------- 步骤列表 ---------------- */

function StepRow({ s, i }: { s: Step; i: number }) {
  const [open, setOpen] = useState(false);
  const detail = s.detail || s.description || "";
  const has = !!(detail || s.sub_steps?.length || s.tools?.length || s.expected_result || s.result_summary);
  const st = s.state || "pending";
  return (
    <li className={cx("plan-step", `is-${st}`, open && "is-open")}>
      <button className={cx("plan-step-line", has && "is-clickable")} disabled={!has} onClick={() => setOpen((o) => !o)}>
        <span className="plan-step-mark">
          {st === "done" ? <Check size={12} /> : st === "error" ? <X size={12} /> : st === "active" ? <Spinner size={11} /> : i + 1}
        </span>
        <span className="plan-step-title">{s.label || s.title}</span>
        {s.risk && s.risk !== "low" && <span className="plan-risk">{String(s.risk).toUpperCase()}</span>}
        {has && <ChevronRight size={13} className={cx("pr-chev", open && "is-open")} />}
      </button>
      {open && has && (
        <div className="plan-step-detail">
          {detail && <p>{detail}</p>}
          {!!s.sub_steps?.length && <ul>{s.sub_steps.map((x, j) => <li key={j}>{String(x)}</li>)}</ul>}
          {!!s.tools?.length && <div className="plan-kv"><span>TOOLS</span><span className="tr-mono">{s.tools.join(", ")}</span></div>}
          {s.expected_result && <div className="plan-kv"><span>EXPECTED</span><span>{s.expected_result}</span></div>}
          {s.result_summary && <div className="plan-kv"><span>RESULT</span><span>{s.result_summary}</span></div>}
        </div>
      )}
    </li>
  );
}

/* ---------------- 计划卡 ---------------- */

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v ?? {}));

export const PlanCard = memo(function PlanCard({ plan }: { plan: Record<string, any> }) {
  const L = useLang();
  const steps: Step[] = plan.steps || [];
  const started = steps.some((s) => s.state && s.state !== "pending") || ["executing", "running", "done", "completed", "confirmed"].includes(String(plan.status));
  const [action, setAction] = useState<"" | "confirmed" | "pending" | "rejected">(
    started ? "confirmed" : String(plan.status) === "rejected" ? "rejected" : "");
  const [view, setView] = useState<"list" | "dag">("list");
  const [edit, setEdit] = useState<null | { title: string; overview: string; steps: Step[]; revision: string }>(null);

  useSignal("planExecutionStarted", () => setAction((a) => (a === "pending" || a === "" ? "confirmed" : a)));
  useSignal("planConfirmFailed", () => setAction((a) => (a === "pending" ? "" : a)));

  const done = steps.filter((s) => s.state === "done").length;
  const payload = () => {
    const p = clone(plan);
    if (edit) {
      p.title = edit.title;
      p.overview = edit.overview;
      p.steps = edit.steps.map((s) => ({ ...s, title: s.title, label: s.title, description: s.detail, detail: s.detail, risk: s.risk || "low" }));
    }
    return JSON.stringify(p);
  };
  const confirm = async () => {
    if (mockMode) return setAction("confirmed");
    try {
      const r = await call<string>("confirmPlan", "");
      if (r === "confirmed") setAction("confirmed");
      else if (r === "pending") setAction("pending");
    } catch { /* 已在后端 toast */ }
  };
  const reject = async () => {
    try {
      if (mockMode || (await call<boolean>("rejectPlan", ""))) setAction("rejected");
    } catch { /* noop */ }
  };
  const saveManual = async () => {
    try {
      if (mockMode || (await call<boolean>("applyPlanEdit", payload()))) setEdit(null);
    } catch (e) {
      pushToast(t(L, "保存计划失败：", "Failed to save plan: ") + String(e));
    }
  };
  const reviseAi = async () => {
    if (!edit?.revision.trim()) return pushToast(t(L, "先写一句修改要求", "Describe the change first"));
    try {
      if (mockMode || (await call<boolean>("revisePlan", edit.revision, payload()))) setEdit(null);
    } catch (e) {
      pushToast(t(L, "提交修改失败：", "Failed to submit revision: ") + String(e));
    }
  };
  const startEdit = () => setEdit({
    title: plan.title || "Plan", overview: plan.overview || "", revision: "",
    steps: clone(steps).map((s) => ({ ...s, title: s.title || s.label || "", detail: s.detail || s.description || "", risk: s.risk || "low" })),
  });

  return (
    <div className="tr-card plan-card">
      <div className="plan-head">
        <span className="plan-icon"><ListOrdered size={15} /></span>
        <div className="plan-head-main">
          <div className="plan-title">{plan.title || "Plan"}</div>
          <div className="plan-meta">
            {plan.badge && <span>{plan.badge}</span>}
            {plan.estimated_total_operations ? <span>· {t(L, `约 ${plan.estimated_total_operations} 次操作`, `~${plan.estimated_total_operations} ops`)}</span> : null}
            {started && steps.length > 0 && <span>· {done}/{steps.length} {t(L, "完成", "done")}</span>}
          </div>
        </div>
        <div className="plan-view-toggle" role="tablist">
          <button role="tab" aria-selected={view === "list"} className={cx(view === "list" && "is-on")} onClick={() => setView("list")}>
            <ListOrdered size={13} />{t(L, "步骤", "Steps")}
          </button>
          <button role="tab" aria-selected={view === "dag"} className={cx(view === "dag" && "is-on")} onClick={() => setView("dag")}>
            <GitBranch size={13} />DAG
          </button>
        </div>
      </div>
      {started && steps.length > 0 && <div className="tr-progress plan-progress"><span style={{ width: `${(done / steps.length) * 100}%` }} /></div>}
      {plan.overview && !edit && <p className="plan-overview">{plan.overview}</p>}

      {!edit && (view === "list" ? (
        <ol className="plan-steps">{steps.map((s, i) => <StepRow key={s.id || i} s={s} i={i} />)}</ol>
      ) : (
        <PlanDag arch={plan.architecture} steps={steps} />
      ))}

      {edit && (
        <div className="plan-edit">
          <div className="plan-edit-hint">{t(L, "可以手动微调，也可以写一句要求让 AI 基于原计划局部修改", "Edit by hand, or describe a change and let the AI revise the plan")}</div>
          <input className="tr-input" value={edit.title} placeholder="Plan title" onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
          <textarea className="tr-input" rows={2} value={edit.overview} placeholder="Overview" onChange={(e) => setEdit({ ...edit, overview: e.target.value })} />
          {edit.steps.map((s, i) => (
            <div key={i} className="plan-edit-step">
              <span className="plan-step-mark">{i + 1}</span>
              <div className="plan-edit-fields">
                <div className="plan-edit-row">
                  <input className="tr-input" value={s.title || ""} onChange={(e) => {
                    const st = [...edit.steps]; st[i] = { ...s, title: e.target.value }; setEdit({ ...edit, steps: st });
                  }} />
                  <select className="tr-input plan-risk-select" value={s.risk || "low"} onChange={(e) => {
                    const st = [...edit.steps]; st[i] = { ...s, risk: e.target.value }; setEdit({ ...edit, steps: st });
                  }}>
                    {["low", "medium", "high"].map((r) => <option key={r} value={r}>{r}</option>)}
                  </select>
                </div>
                <textarea className="tr-input" rows={2} value={s.detail || ""} onChange={(e) => {
                  const st = [...edit.steps]; st[i] = { ...s, detail: e.target.value }; setEdit({ ...edit, steps: st });
                }} />
              </div>
            </div>
          ))}
          <textarea className="tr-input" rows={2} value={edit.revision}
            placeholder={t(L, "例如：第 3 步改成先做低分辨率预览；去掉第 8 步", "e.g. make step 3 a low-res preview first; drop step 8")}
            onChange={(e) => setEdit({ ...edit, revision: e.target.value })} />
          <div className="tr-card-actions">
            <Button size="sm" variant="ghost" onClick={() => setEdit(null)}>{t(L, "取消", "Cancel")}</Button>
            <Button size="sm" variant="secondary" onClick={saveManual}>{t(L, "保存手动修改", "Save edits")}</Button>
            <Button size="sm" variant="primary" onClick={reviseAi}><Sparkles size={13} />{t(L, "AI 局部修改", "Revise with AI")}</Button>
          </div>
        </div>
      )}

      {!edit && (
        <div className="plan-foot">
          {action === "" ? (
            <>
              <Button size="sm" variant="ghost" onClick={startEdit}><Pencil size={13} />{t(L, "修改计划", "Edit plan")}</Button>
              <span className="plan-foot-spacer" />
              <Button size="sm" variant="secondary" onClick={reject}>{t(L, "驳回", "Reject")}</Button>
              <Button size="sm" variant="primary" onClick={confirm}>{t(L, "确认执行", "Approve & run")}</Button>
            </>
          ) : (
            <span className={cx("plan-state", `is-${action}`)}>
              {action === "confirmed" ? <><Check size={13} />{t(L, "计划已确认 · 执行中/已执行", "Plan approved")}</> :
                action === "pending" ? <><Spinner size={11} />{t(L, "计划确认中，等待生成收尾", "Approving — waiting for the plan to finish")}</> :
                <><X size={13} />{t(L, "计划已驳回", "Plan rejected")}</>}
            </span>
          )}
        </div>
      )}
    </div>
  );
});

/* ---------------- 生成中的计划 ---------------- */

export const PlanStreamCard = memo(function PlanStreamCard({ block }: { block: Record<string, any> }) {
  const L = useLang();
  const steps: Step[] = block.steps || [];
  return (
    <div className="tr-card plan-card is-streaming">
      <div className="plan-head">
        <span className="plan-icon"><ListOrdered size={15} /></span>
        <div className="plan-head-main">
          <div className="plan-title">{block.title || "Plan"}</div>
          <div className="plan-meta"><span className="shimmer-text">{t(L, "正在生成计划…", "Drafting plan…")}</span></div>
        </div>
      </div>
      {block.overview && <p className="plan-overview">{block.overview}</p>}
      <ol className="plan-steps">{steps.map((s, i) => <StepRow key={i} s={typeof s === "string" ? { title: s } : s} i={i} />)}</ol>
      {steps.length > 1 && <PlanDag arch={block.architecture} steps={steps} streaming />}
    </div>
  );
});
