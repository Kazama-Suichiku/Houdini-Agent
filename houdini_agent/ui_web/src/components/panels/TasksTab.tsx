// 后台任务：Agent 运行状态、Meshy 后台任务进度、待确认的场景变更。
// 数据：inspectorState()（bgTasksChanged 驱动）。对应 QML InspectorPanel 的「后台任务与变更」段。
import { Box, Check, CheckCheck, ListChecks, Square, Undo2 } from "lucide-react";
import { Button, Spinner } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Progress } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";
import { useInspector } from "./InspectorTab";

export function TasksTab() {
  const lang = useLang();
  const { st } = useInspector();
  const running = useCtl<boolean>("running");
  const stopping = useCtl<boolean>("stopping");
  const phase = useCtl<string>("statusPhase");
  const bg = st.bgRunning || [];
  const pending = st.pendingOps || 0;
  const nothing = !running && bg.length === 0 && pending === 0;
  return (
    <div className="tasks">
      {running && (
        <div className="task-card is-live">
          <span className="task-pulse" />
          <div className="task-main">
            <div className="task-title">{phase || t(lang, "Agent 执行中…", "Agent running…")}</div>
            <div className="task-sub">{t(lang, "当前会话", "Current conversation")}</div>
          </div>
          <Button size="sm" variant="secondary" disabled={!!stopping} onClick={() => rpc("stop")}>
            {stopping ? <Spinner size={12} /> : <Square size={12} />}{t(lang, "停止", "Stop")}
          </Button>
        </div>
      )}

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
          desc={t(lang, "耗时较久的 Meshy 生成可在卡片上「转入后台」，进度会显示在这里。", "Long Meshy generations can be moved to the background; their progress shows up here.")} />
      )}

      {((st.bgDone || 0) > 0 || (st.bgFail || 0) > 0) && (
        <div className="task-summary">
          <Check size={13} />
          <span>{t(lang, `${st.bgDone || 0} 个已结束`, `${st.bgDone || 0} finished`)}</span>
          {(st.bgFail || 0) > 0 && <Badge tone="danger">{st.bgFail} {t(lang, "失败", "failed")}</Badge>}
        </div>
      )}
    </div>
  );
}
