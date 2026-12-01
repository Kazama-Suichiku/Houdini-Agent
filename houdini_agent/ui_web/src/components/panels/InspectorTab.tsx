// 概览（Inspector）：环境 / 上下文 / 连接器 / 后台任务摘要。对应 QML InspectorPanel。
// 数据：inspectorState()；相关 Controller 属性或信号变化时重拉。
import { useCallback, useEffect, useState } from "react";
import { Box, ChevronRight, FolderOpen, Monitor, Plug, RefreshCw, ScrollText, Settings, Workflow } from "lucide-react";
import { IconButton, MenuButton, Switch, cx } from "../ui";
import { useApp, useCtl } from "../../store";
import { useSignal, t, useLang } from "../../hooks";
import { Badge, Progress } from "../dialogs/kit";
import { openDialog, rpc, rpcSafe } from "../dialogs/rpc";
import type { PanelName } from "./SidePanel";

export interface InspState {
  houdiniConnected?: boolean; instanceLabel?: string; instanceCount?: number; hipName?: string; hipPath?: string; hipDir?: string;
  scenePath?: string; sceneSelection?: string; ctxPct?: number; ctxText?: string; tokenText?: string; meshyConnected?: boolean;
  meshyBalance?: number; rulesCount?: number; pluginsCount?: number; skillsCount?: number; connectorCount?: number; running?: boolean;
  statusPhase?: string; pendingOps?: number; bgRunning?: { op: string; label: string; stage: string; progress: number }[];
  bgDone?: number; bgFail?: number;
}

/** inspectorState 的共享钩子（概览与任务页共用） */
export function useInspector() {
  const [st, setSt] = useState<InspState>({});
  const key = useApp((s) => [
    s.ctl.houdiniConnected, s.ctl.activeInstanceLabel, s.ctl.houdiniInstanceCount, s.ctl.scenePath, s.ctl.sceneSelection,
    s.ctl.ctxText, s.ctl.running, s.ctl.statusPhase, s.ctl.pendingOps, s.ctl.cookRealtime, s.ctl.memoryEnabled,
  ].join("|"));
  const reload = useCallback(() => rpcSafe<InspState>({}, "inspectorState").then(setSt), []);
  useEffect(() => {
    reload();
  }, [key, reload]);
  useSignal("bgTasksChanged", reload);
  useSignal("meshyAccountChanged", reload);
  useSignal("managementChanged", reload);
  useSignal("sessionsChanged", reload);
  return { st, reload };
}

export function InspectorTab({ onGoto }: { onGoto: (p: PanelName) => void }) {
  const lang = useLang();
  const { st } = useInspector();
  const cook = useCtl<boolean>("cookRealtime");
  const memory = useCtl<boolean>("memoryEnabled");
  const running = useCtl<boolean>("running");
  const [instItems, setInstItems] = useState<{ label?: string; val?: string; checked?: boolean; sep?: boolean }[]>([]);
  const pct = Math.max(0, Math.min(1, st.ctxPct || 0));
  const bgN = (st.bgRunning || []).length;
  const hipText = st.hipName && st.hipDir ? `${st.hipName} · ${st.hipDir}` : st.hipDir || st.hipName || t(lang, "未保存的工程", "Unsaved scene");

  return (
    <div className="insp">
      <section className="insp-sec">
        <div className="insp-h">{t(lang, "环境", "Environment")}</div>
        <MenuButton placement="bottom-start" items={() => instItems.map((i, n) => i.sep
          ? { key: "sep" + n, label: "", separator: true }
          : { key: String(i.val) + n, label: i.label, checked: i.checked, onSelect: () => rpc("selectHoudiniInstance", i.val) })}
          trigger={({ onClick, ref }) => (
            <button ref={ref} className="insp-row is-btn" onClick={() => {
              rpcSafe<typeof instItems>([], "houdiniInstanceItems").then((x) => {
                setInstItems(x);
                onClick();
              });
            }}>
              <Monitor className="insp-ic" />
              <span className="insp-main">{st.instanceLabel || (st.houdiniConnected ? "Houdini" : t(lang, "未连接 Houdini", "Houdini not connected"))}</span>
              <span className={cx("insp-led", st.houdiniConnected && "is-on")} />
              <ChevronRight className="insp-chev" />
            </button>
          )} />
        <button className="insp-row is-btn" onClick={() => rpc("openHipFolder")}>
          <FolderOpen className="insp-ic" />
          <span className="insp-main insp-ellipsis" title={st.hipPath || ""}>{hipText}</span>
        </button>
        <div className="insp-row">
          <Workflow className="insp-ic" />
          <span className="insp-main insp-ellipsis kit-mono">
            {st.scenePath || "/obj"}{st.sceneSelection ? <span className="kit-muted"> · {st.sceneSelection}</span> : null}
          </span>
          <IconButton size="sm" icon={<RefreshCw />} label={t(lang, "刷新场景上下文", "Refresh scene context")} onClick={() => rpc("refreshContext")} />
        </div>
        <div className="insp-row">
          <span className="insp-main">{t(lang, "实时 Cook 视口", "Realtime viewport cook")}</span>
          <Switch checked={!!cook} onChange={(v) => rpc("setCookRealtime", v)} label="cook" />
        </div>
        <div className="insp-row">
          <span className="insp-main">{t(lang, "长期记忆", "Long-term memory")}</span>
          <Switch checked={!!memory} onChange={(v) => rpc("setMemoryEnabled", v)} label="memory" />
        </div>
      </section>

      <section className="insp-sec">
        <button className="insp-h is-btn" onClick={() => openDialog("token")}>
          {t(lang, "上下文", "Context")}<ChevronRight size={13} />
          <span className="insp-h-right kit-mono">{Math.round(pct * 100)}%</span>
        </button>
        <Progress value={pct} tone={pct > 0.85 ? "warn" : "info"} />
        <div className="insp-row is-sub">
          <span className="insp-main kit-mono kit-muted">{st.ctxText || "0 / 200k"}</span>
          <button className="kit-link" onClick={() => rpc("menuAction", "optimize")}>{t(lang, "压缩", "Compact")}</button>
        </div>
      </section>

      <section className="insp-sec">
        <button className="insp-h is-btn" onClick={() => openDialog("settings", { page: "plugins" })}>
          {t(lang, "连接器", "Connectors")}<ChevronRight size={13} />
          <span className="insp-h-right">{t(lang, `已连接 ${st.connectorCount || 0} 个`, `${st.connectorCount || 0} connected`)}</span>
        </button>
        <button className="insp-row is-btn" onClick={() => (st.houdiniConnected ? rpc("refreshContext") : rpc("openHoudini"))}>
          <Plug className="insp-ic" />
          <span className="insp-main">Houdini Bridge</span>
          <Badge tone={st.houdiniConnected ? "ok" : "muted"}>{st.houdiniConnected ? t(lang, "在线", "Online") : t(lang, "离线", "Offline")}</Badge>
        </button>
        <button className="insp-row is-btn" onClick={() => onGoto("library")}>
          <Box className="insp-ic" />
          <span className="insp-main">Meshy 3D</span>
          <Badge tone={st.meshyConnected ? "ok" : "muted"}>
            {st.meshyConnected ? ((st.meshyBalance ?? -1) >= 0 ? `${st.meshyBalance} cr` : t(lang, "已连接", "Connected")) : t(lang, "未登录", "Signed out")}
          </Badge>
        </button>
        <button className="insp-row is-btn" onClick={() => openDialog("settings", { page: "rules" })}>
          <ScrollText className="insp-ic" />
          <span className="insp-main">{t(lang, "规则 · Skills · 插件", "Rules · Skills · Plugins")}</span>
          <span className="kit-mono kit-muted">{st.rulesCount || 0}/{st.skillsCount || 0}/{st.pluginsCount || 0}</span>
        </button>
      </section>

      <section className="insp-sec">
        <button className="insp-h is-btn" onClick={() => onGoto("tasks")}>
          {t(lang, "后台任务", "Background tasks")}<ChevronRight size={13} />
        </button>
        <div className="insp-row is-sub">
          <span className="insp-main kit-muted">
            {running ? (st.statusPhase || t(lang, "Agent 执行中…", "Agent running…"))
              : bgN > 0 ? t(lang, `${bgN} 个进行中`, `${bgN} running`)
              : (st.pendingOps || 0) > 0 ? t(lang, `${st.pendingOps} 个场景变更待确认`, `${st.pendingOps} scene changes to review`)
              : (st.bgDone || 0) > 0 ? t(lang, `${st.bgDone} 个已结束`, `${st.bgDone} finished`)
              : t(lang, "当前无后台任务", "No background tasks")}
          </span>
          {(st.bgFail || 0) > 0 && <Badge tone="danger">{st.bgFail} {t(lang, "失败", "failed")}</Badge>}
        </div>
      </section>

      <div className="insp-foot">
        <span className="kit-muted kit-mono">{st.tokenText || ""}</span>
        <IconButton size="sm" icon={<Settings />} label={t(lang, "设置", "Settings")} onClick={() => openDialog("settings")} />
      </div>
    </div>
  );
}

