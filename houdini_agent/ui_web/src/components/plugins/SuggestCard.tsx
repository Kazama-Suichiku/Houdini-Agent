// 对话里的插件推荐卡（block kind = plugin_suggest，由 agent 的 suggest_plugins 工具放出）。
// 安装只能由用户点“添加” → 审核框确认；已装但停用的显示“启用”。状态跟着 pluginsChanged 实时更新。
import { Blocks, Plus, Power } from "lucide-react";
import { t, useLang } from "../../hooks";
import { Button } from "../ui";
import { rpc, useRpc } from "../dialogs/rpc";
import { PLUGIN_SIGNALS, PluginIcon, TrustCheck, metaLine, stage } from "./parts";
import { VerifyBadge } from "./connect";
import { openPluginsPage } from "./view";
import type { PluginCatalog } from "./types";
import type { Block } from "../../types";
import "./plugins.css";

const EMPTY: PluginCatalog = { plugins: [], updated: "", error: "" };

export function PluginSuggestCard({ block }: { block: Block }) {
  const lang = useLang();
  const { data } = useRpc<PluginCatalog>("pluginCatalog", [], EMPTY, { signals: PLUGIN_SIGNALS });
  const ids = Array.isArray(block.ids) ? (block.ids as string[]) : [];
  // Registry 长尾（未验证）不在目录列表里，卡片数据随块带来；装好后以目录列表里的为准
  const extra = Array.isArray(block.cards) ? (block.cards as PluginCatalog["plugins"]) : [];
  const items = ids.map((id) => data.plugins.find((p) => p.id === id) || extra.find((p) => p.id === id))
    .filter(Boolean) as PluginCatalog["plugins"];
  return (
    <div className="ps-card">
      <div className="ps-head">
        <Blocks size={14} />
        <span>{t(lang, "推荐插件", "Suggested plugins")}</span>
        {typeof block.reason === "string" && block.reason && <span className="ps-reason">· {block.reason}</span>}
      </div>
      {items.map((p) => (
        <div key={p.id} className="ps-row">
          <PluginIcon icon={p.icon} name={p.name} size={32} />
          <div className="ps-main" role="button" tabIndex={0} onClick={() => openPluginsPage(p.id)}
            onKeyDown={(e) => e.key === "Enter" && openPluginsPage(p.id)}>
            <div className="pg-card-name"><span>{p.name}</span><TrustCheck trust={p.trust} /><VerifyBadge v={p.verify} /></div>
            <div className="pg-card-desc">{p.description}</div>
            <div className="pg-card-meta"><span>{metaLine(lang, p)}</span></div>
          </div>
          {!p.installed ? (
            <Button size="sm" variant="primary" onClick={() => stage("stagePlugin", "catalog:" + p.id, p.name)}>
              <Plus size={13} />{t(lang, "添加", "Add")}
            </Button>
          ) : !p.enabled ? (
            <Button size="sm" variant="secondary" onClick={() => rpc("setPluginEnabled", p.id, true)}>
              <Power size={13} />{t(lang, "启用", "Enable")}
            </Button>
          ) : p.needs_setup ? (
            <Button size="sm" variant="secondary" onClick={() => openPluginsPage(p.id)}>{t(lang, "去配置", "Set up")}</Button>
          ) : (
            <span className="pg-tag">{t(lang, "已安装", "Installed")}</span>
          )}
        </div>
      ))}
      {items.length === 0 && <div className="kit-muted ps-empty">{t(lang, "这些插件已不在目录里。", "These plugins are no longer in the catalog.")}</div>}
      <div className="ps-foot">{t(lang, "安装前会列出它要运行的命令，由你确认。", "You'll review the commands it runs before it installs.")}</div>
    </div>
  );
}
