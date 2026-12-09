// 输入框 + 菜单里的「连接器」页：本会话能用的 MCP 服务器，逐个开关（只影响这段对话），附状态。
import { ArrowLeft, Blocks, ExternalLink } from "lucide-react";
import { t } from "../../hooks";
import type { Lang } from "../plugins/parts";
import { Spinner, Switch, Tooltip, cx } from "../ui";
import { rpc, useRpc } from "../dialogs/rpc";
import { openPluginsPage } from "../plugins/view";

export interface SessionConnector {
  name: string; kind: "plugin" | "user_config"; plugin: string; transport: string;
  status: "connected" | "needs_auth" | "needs_setup" | "failed" | "pending" | "disabled";
  tool_count: number; enabled_in_session: boolean; error?: string;
  /** 社区账号里已有授权 / key（换电脑也在）或没有；没登录社区账号时不带 */
  account?: "authorized" | "none";
}

const SIGNALS = ["connectorsChanged", "pluginsChanged", "managementChanged"];

export function useSessionConnectors(enabled = true) {
  return useRpc<SessionConnector[]>("sessionConnectors", [], [], { signals: SIGNALS, enabled });
}

function statusText(lang: Lang, c: SessionConnector) {
  switch (c.status) {
    case "connected": return t(lang, `${c.tool_count} 个工具`, `${c.tool_count} tools`);
    case "needs_auth": return c.account === "authorized"
      ? t(lang, "账号已授权，本机未连接", "Authorized on account, not connected here")
      : t(lang, "需要登录", "Sign-in required");
    case "needs_setup": return t(lang, "需要填写 key", "Needs a key");
    case "failed": return t(lang, "连接失败", "Failed");
    case "disabled": return t(lang, "插件已停用", "Plugin disabled");
    default: return t(lang, "连接中…", "Connecting…");
  }
}

export function ConnectorsPanel({ lang, onBack, onClose }: { lang: Lang; onBack: () => void; onClose: () => void }) {
  const { data: rows, loading } = useSessionConnectors();
  const manage = (pid: string) => {
    onClose();
    openPluginsPage(pid || null);
  };
  return (
    <div className="ui-menu cp-conn" role="menu">
      <button className="ui-menu-item cp-conn-back" onClick={onBack}>
        <span className="ui-menu-icon"><ArrowLeft /></span>
        <span className="ui-menu-label">{t(lang, "连接器", "Connectors")}</span>
        {loading && <Spinner size={12} />}
      </button>
      <div className="ui-menu-sep" />
      {rows.length === 0 && !loading && (
        <div className="cp-conn-empty">{t(lang, "还没有安装连接器。", "No connectors installed yet.")}</div>
      )}
      {rows.map((c) => {
        const fixable = c.status === "needs_auth" || c.status === "needs_setup" || c.status === "disabled";
        return (
          <div key={c.name} className={cx("cp-conn-row", !c.enabled_in_session && "is-off")}>
            <span className={cx("cp-conn-dot", `is-${c.status}`)} />
            <span className="cp-conn-main">
              <span className="cp-conn-name">{c.name}</span>
              <Tooltip label={c.error || statusText(lang, c)}>
                <button className={cx("cp-conn-status", fixable && "is-link")} disabled={!fixable}
                  onClick={() => manage(c.plugin)}>
                  {statusText(lang, c)}{fixable && <ExternalLink />}
                </button>
              </Tooltip>
            </span>
            <Switch checked={c.enabled_in_session} label={c.name} disabled={c.status === "disabled"}
              onChange={(v) => rpc("setSessionConnector", c.name, v)} />
          </div>
        );
      })}
      <div className="ui-menu-sep" />
      <button className="ui-menu-item" onClick={() => manage("")}>
        <span className="ui-menu-icon"><Blocks /></span>
        <span className="ui-menu-label">{t(lang, "管理连接器…", "Manage connectors…")}</span>
      </button>
      <div className="cp-conn-foot">{t(lang, "开关只影响这段对话。", "Switches apply to this chat only.")}</div>
    </div>
  );
}
