// 任务（对齐 Claude 桌面端任务面板）：本会话 Agent 运行状态、其他正在跑的会话、Agent 起的后台命令
// （运行时长 / 实时输出 / 停止）、Meshy 后台任务进度、待确认的场景变更、已结束记录。
// 数据：inspectorState()（bgTasksChanged 驱动：后台命令开始 / 结束、Meshy 进度）+ 会话列表。
import { useEffect, useState } from "react";
import { Box, CheckCheck, ChevronRight, CircleCheck, CircleX, ListChecks, MessageSquare, Square, SquareTerminal, Trash2, Undo2 } from "lucide-react";
import { Button, IconButton, Spinner, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Progress } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";
import { useInspector, type BgHistory, type InspState } from "./InspectorTab";
import { act, useSessions } from "../sidebar/rpc";
import { phaseText } from "./phase";

export function TasksTab() {
  const lang = useLang();
  const { st } = useInspector();
  const running = useCtl<boolean>("running");
  const stopping = useCtl<boolean>("stopping");
  const phase = useCtl<string>("statusPhase");
  const bg = st.bgRunning || [];
  const shells = st.shellRunning || [];
  const others = useSessions().filter((s) => s.running && !s.active);
  const pending = st.pendingOps || 0;
  const history = st.bgHistory || [];
  const nothing = !running && bg.length === 0 && shells.length === 0 && others.length === 0 && pending === 0 && history.length === 0;
  return (
    <div className="tasks">
      {running && (
        <div className="task-card is-live">
          <span className="task-pulse" />
          <div className="task-main">
            <div className="task-title">{phaseText(phase || "", lang)}</div>
            <div className="task-sub">{t(lang, "当前会话", "Current conversation")}</div>
          </div>
          <Button size="sm" variant="secondary" disabled={!!stopping} onClick={() => rpc("stop")}>
            {stopping ? <Spinner size={12} /> : <Square size={12} />}{t(lang, "停止", "Stop")}
          </Button>
        </div>
      )}

      {others.map((s) => (
        <div key={s.id} className="task-card is-live">
          <span className="task-pulse" />
          <div className="task-main">
            <div className="task-title">{s.title || t(lang, "新对话", "New chat")}</div>
            <div className="task-sub">{t(lang, "另一个会话 · 运行中", "Another chat · running")}</div>
          </div>
          <Button size="sm" variant="secondary" onClick={() => act("switchSession", s.idx)}>
            <MessageSquare size={12} />{t(lang, "查看", "Open")}
          </Button>
        </div>
      ))}

      {shells.map((j) => <ShellJobCard key={j.id} job={j} />)}

      {bg.map((b) => (
        <div key={b.op} className="task-card">
          <span className="task-icon"><Box size={15} /></span>
          <div className="task-main">
            <div className="task-title-row">
              <span className="task-title">{b.label || "Meshy"}</span>
              <span className="kit-mono kit-muted">{b.progress || 0}%</span>
            </div>
            {b.stage && <div className="task-sub">{b.stage}</div>}
            <Progress value={(b.progress || 0) / 100} />
          </div>
        </div>
      ))}

      {pending > 0 && (
        <div className="task-card is-review">
          <div className="task-main">
            <div className="task-title">{t(lang, `${pending} 个场景变更待确认`, `${pending} scene changes to review`)}</div>
            <div className="task-sub">{t(lang, "保留会写入工程；撤销会回退这些节点操作。", "Keep commits them to the scene; undo reverts these node operations.")}</div>
            <div className="task-actions">
              <Button size="sm" variant="secondary" onClick={() => rpc("undoAll")}><Undo2 size={13} />{t(lang, "全部撤销", "Undo all")}</Button>
              <Button size="sm" variant="primary" onClick={() => rpc("keepAll")}><CheckCheck size={13} />{t(lang, "全部保留", "Keep all")}</Button>
            </div>
          </div>
        </div>
      )}

      {nothing && (
        <Empty icon={<ListChecks />} title={t(lang, "当前无后台任务", "No background tasks")}
          desc={t(lang, "Agent 在后台跑的命令（导出、渲染等）和转入后台的 Meshy 生成会显示在这里，可以看输出、随时停止。",
            "Commands the agent runs in the background (exports, renders) and background Meshy generations show up here.")} />
      )}

      {history.length > 0 && <History items={history} fail={st.bgFail || 0} />}
    </div>
  );
}

const PAGE = 10;

type ShellJob = NonNullable<InspState["shellRunning"]>[number];

/** 后台命令：标题 + 命令 + 已运行时长；展开看实时输出（1.5 秒刷新）；可停止。 */
function ShellJobCard({ job }: { job: ShellJob }) {
  const lang = useLang();
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [open, setOpen] = useState(false);
  const [out, setOut] = useState("");
  const [stopping, setStopping] = useState(false);
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(id);
  }, []);
  useEffect(() => {
    if (!open) return;
    const load = () => rpc<string>("bgJobOutput", job.id).then((s) => setOut(String(s || ""))).catch(() => {});
    load();
    const id = window.setInterval(load, 1500);
    return () => window.clearInterval(id);
  }, [open, job.id]);
  return (
    <div className="task-card task-shell">
      <span className="task-icon"><SquareTerminal size={15} /></span>
      <div className="task-main">
        <button className="task-shell-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <ChevronRight size={14} className={cx("task-chev", open && "is-open")} />
          <span className="task-title">{job.label}</span>
          <span className="task-row-meta">{fmtDur(job.started, now, lang) || t(lang, "刚开始", "Just started")}</span>
        </button>
        <code className="task-cmd" title={job.command}>{job.command}</code>
        {open && <pre className="task-out">{out || t(lang, "还没有输出", "No output yet")}</pre>}
      </div>
      <Button size="sm" variant="secondary" disabled={stopping}
        onClick={() => { setStopping(true); rpc("stopBgJob", job.id).catch(() => {}); }}>
        {stopping ? <Spinner size={12} /> : <Square size={12} />}{t(lang, "停止", "Stop")}
      </Button>
    </div>
  );
}

/** 已结束的后台任务：可折叠分组，每条点开看状态、时间、任务号和结果。 */
function History({ items, fail }: { items: BgHistory[]; fail: number }) {
  const lang = useLang();
  const [open, setOpen] = useState(true);
  const [shown, setShown] = useState(PAGE);
  const [expanded, setExpanded] = useState<string | null>(null);
  return (
    <div className="task-hist">
      <div className="task-hist-head">
        <button className="task-hist-toggle" onClick={() => setOpen((o) => !o)}>
          <ChevronRight size={14} className={cx("task-chev", open && "is-open")} />
          <span>{t(lang, `已完成 ${items.length}`, `Finished ${items.length}`)}</span>
          {fail > 0 && <Badge tone="danger">{fail} {t(lang, "失败", "failed")}</Badge>}
        </button>
        <IconButton size="sm" icon={<Trash2 size={14} />} label={t(lang, "清空记录", "Clear history")} onClick={() => rpc("clearBgHistory")} />
      </div>
      {open && items.slice(0, shown).map((h) => {
        const isOpen = expanded === h.op;
        return (
          <div key={h.op} className={cx("task-row", isOpen && "is-open", !h.ok && "is-fail")}>
            <button className="task-row-head" onClick={() => setExpanded(isOpen ? null : h.op)}>
              <ChevronRight size={14} className={cx("task-chev", isOpen && "is-open")} />
              {h.ok ? <CircleCheck size={15} className="task-ok" /> : <CircleX size={15} className="task-bad" />}
              <span className="task-row-title">{h.label}</span>
              <span className="task-row-meta">{fmtDur(h.started, h.ended, lang)}</span>
            </button>
            {isOpen && (
              <div className="task-row-body">
                <dl className="task-kv">
                  <dt>{t(lang, "状态", "Status")}</dt>
                  <dd>{h.ok ? t(lang, "成功", "Succeeded") : t(lang, "失败", "Failed")}{h.stage ? ` · ${h.stage}` : ""}</dd>
                  {h.started > 0 && <><dt>{t(lang, "开始", "Started")}</dt><dd>{fmtTime(h.started)}</dd></>}
                  {h.ended > 0 && <><dt>{t(lang, "结束", "Ended")}</dt><dd>{fmtTime(h.ended)}</dd></>}
                  {h.tool && <><dt>{t(lang, "工具", "Tool")}</dt><dd className="kit-mono">{h.tool}</dd></>}
                  {h.command && <><dt>{t(lang, "命令", "Command")}</dt><dd className="kit-mono">{h.command}</dd></>}
                  <dt>{t(lang, "任务号", "Task id")}</dt><dd className="kit-mono">{h.op}</dd>
                </dl>
                {h.summary
                  ? <pre className="task-out">{h.summary}</pre>
                  : <div className="task-sub">{t(lang, "没有输出", "No output")}</div>}
              </div>
            )}
          </div>
        );
      })}
      {open && items.length > shown && (
        <button className="task-more" onClick={() => setShown((n) => n + PAGE)}>{t(lang, "显示更多", "Show more")}</button>
      )}
    </div>
  );
}

function fmtDur(a: number, b: number, lang: ReturnType<typeof useLang>) {
  if (!a || !b || b < a) return "";
  const s = Math.round(b - a);
  if (s < 60) return t(lang, `${s}秒`, `${s}s`);
  const m = Math.floor(s / 60);
  if (m < 60) return t(lang, `${m}分钟 ${s % 60}秒`, `${m}m ${s % 60}s`);
  return t(lang, `${Math.floor(m / 60)}小时 ${m % 60}分钟`, `${Math.floor(m / 60)}h ${m % 60}m`);
}

function fmtTime(ts: number) {
  const d = new Date(ts * 1000);
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : d.toLocaleString([], { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
