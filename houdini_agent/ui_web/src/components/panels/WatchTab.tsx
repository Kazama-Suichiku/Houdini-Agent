// 值班（定时监控任务）：新建 / 暂停 / 立即运行 / 删除。对应 QML WatchPanel。
import { useState } from "react";
import { Activity, Box, MessageSquareText, Pause, Play, Plus, Timer, Trash2, Zap } from "lucide-react";
import { Button, IconButton, cx } from "../ui";
import { t, useLang } from "../../hooks";
import { Badge, Empty, Field, TextArea, TextInput } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";

interface Watch { id: string; name: string; kind: string; interval_min: number; prompt: string; enabled: boolean; last_run_text: string; last_status: string }

export function WatchTab() {
  const lang = useLang();
  const { data: tasks, reload } = useRpc<Watch[]>("watchItems", [], [], { signals: ["watchTasksChanged"] });
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ name: "", interval: "10", kind: "houdini_health", prompt: "" });
  const kinds = [
    { k: "houdini_health", label: t(lang, "Houdini 场景巡检", "Houdini scene check"), icon: <Activity size={14} /> },
    { k: "meshy_watch", label: t(lang, "Meshy 任务监听", "Meshy task watcher"), icon: <Box size={14} /> },
    { k: "prompt", label: t(lang, "定时发送 Prompt", "Scheduled prompt"), icon: <MessageSquareText size={14} /> },
  ];
  const kindLabel = (k: string) => kinds.find((x) => x.k === k)?.label || k;
  const add = () => {
    if (!f.name.trim()) return;
    rpc("addWatchTask", f.name.trim(), Math.max(1, Math.min(1440, parseInt(f.interval) || 10)), f.kind, f.prompt.trim()).then(reload);
    setF({ ...f, name: "", prompt: "" });
    setAdding(false);
  };
  return (
    <div className="watch">
      <div className="watch-head">
        <div>
          <div className="watch-title">{t(lang, "值班任务", "Watch tasks")}</div>
          <div className="watch-sub">{t(lang, "按间隔自动巡检场景、监听 Meshy 任务或发送提示词。", "Run scene checks, watch Meshy jobs or send prompts on a schedule.")}</div>
        </div>
        {!adding && <Button size="sm" variant="secondary" onClick={() => setAdding(true)}><Plus size={13} />{t(lang, "新建", "New")}</Button>}
      </div>

      {adding && (
        <div className="watch-form">
          <div className="watch-kinds">
            {kinds.map((k) => (
              <button key={k.k} className={cx("watch-kind", f.kind === k.k && "is-on")} onClick={() => setF({ ...f, kind: k.k })}>
                {k.icon}<span>{k.label}</span>
              </button>
            ))}
          </div>
          <div className="watch-row">
            <Field label={t(lang, "名称", "Name")}>
              <TextInput autoFocus value={f.name} placeholder={t(lang, "如：每 10 分钟检查 Houdini 连接", "e.g. Check the Houdini link every 10 min")}
                onChange={(e) => setF({ ...f, name: e.target.value })} onKeyDown={(e) => e.key === "Enter" && add()} />
            </Field>
            <Field label={t(lang, "间隔（分钟）", "Every (min)")}>
              <TextInput mono value={f.interval} inputMode="numeric" onChange={(e) => setF({ ...f, interval: e.target.value.replace(/\D/g, "") })} />
            </Field>
          </div>
          {f.kind === "prompt" && (
            <Field label={t(lang, "提示词", "Prompt")}>
              <TextArea rows={3} value={f.prompt} placeholder={t(lang, "到点后自动发给 Agent 的指令…", "Instruction sent to the agent each time…")}
                onChange={(e) => setF({ ...f, prompt: e.target.value })} />
            </Field>
          )}
          <div className="watch-form-actions">
            <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>{t(lang, "取消", "Cancel")}</Button>
            <Button size="sm" variant="primary" disabled={!f.name.trim()} onClick={add}>{t(lang, "添加", "Add")}</Button>
          </div>
        </div>
      )}

      {tasks.length === 0 && !adding ? (
        <Empty icon={<Timer />} title={t(lang, "暂无值班任务", "No watch tasks")}
          desc={t(lang, "添加定时巡检或提醒，助手会按时执行并在这里记录结果。", "Add a scheduled check or reminder; results are logged here.")}>
          <Button size="sm" variant="secondary" onClick={() => setAdding(true)}><Plus size={13} />{t(lang, "新建任务", "New task")}</Button>
        </Empty>
      ) : (
        <div className="watch-list">
          {tasks.map((w) => (
            <div key={w.id} className={cx("watch-item", !w.enabled && "is-off")}>
              <span className={cx("watch-led", w.enabled && "is-on")} />
              <div className="watch-main">
                <div className="watch-name">{w.name}</div>
                <div className="watch-meta">
                  <Badge>{kindLabel(w.kind)}</Badge>
                  <span>{t(lang, `每 ${w.interval_min} 分钟`, `every ${w.interval_min} min`)}</span>
                </div>
                <div className="watch-last">{[w.last_status, w.last_run_text].filter(Boolean).join(" · ")}</div>
                {w.kind === "prompt" && w.prompt && <div className="watch-prompt">{w.prompt}</div>}
              </div>
              <div className="watch-actions">
                <IconButton size="sm" icon={<Zap />} label={t(lang, "立即运行", "Run now")} onClick={() => rpc("runWatchTaskNow", w.id)} />
                <IconButton size="sm" icon={w.enabled ? <Pause /> : <Play />} label={w.enabled ? t(lang, "暂停", "Pause") : t(lang, "启用", "Resume")}
                  onClick={() => rpc("toggleWatchTask", w.id, !w.enabled).then(reload)} />
                <IconButton size="sm" icon={<Trash2 />} label={t(lang, "删除", "Delete")} onClick={() => rpc("deleteWatchTask", w.id).then(reload)} />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
