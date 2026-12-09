// 安装前审核弹窗：stage() 发 ui:plugin-staging → 显示「正在获取…」；后端完成后发 pluginStaged(json: PluginStage)。
// 取消 → discardPlugin(token)；安装 → commitPlugin(token)。在 App 里常驻挂载（离开插件页也能收到结果）。
import { useEffect, useRef, useState } from "react";
import { Globe, Terminal } from "lucide-react";
import { onEvent } from "../../bridge";
import { t, useLang, useSignal } from "../../hooks";
import { Button, Spinner } from "../ui";
import { Modal } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";
import { PluginIcon, TrustCheck, sourceText, trustHint, trustLabel } from "./parts";
import { hookText } from "./PluginDetail";
import { InputsForm, VerifyBadge, changedValues, missingRequired, type InputValues } from "./connect";
import type { PluginStage } from "./types";

export function PluginInstallHost() {
  const lang = useLang();
  const [pending, setPending] = useState<string | null>(null);
  const [st, setSt] = useState<PluginStage | null>(null);
  const [busy, setBusy] = useState(false);
  const [values, setValues] = useState<InputValues>({});
  const waiting = useRef("");      // 正在等的请求 id；不是它的结果（取消后才到的、被新请求顶掉的）直接丢弃

  useEffect(() => onEvent((ev) => {
    if (ev.kind === "ui:plugin-staging") {
      waiting.current = String((ev.data as any)?.rid || "");
      setSt(null);
      setValues({});
      setBusy(false);
      setPending(String((ev.data as any)?.label || ""));
    } else if (ev.kind === "ui:plugin-staging-failed") {
      if ((ev.data as any)?.rid !== waiting.current) return;
      waiting.current = "";
      setSt({ rid: "", token: "", error: String((ev.data as any)?.error || "?"), detail: null, replaces: "" });
    }
  }), []);

  useSignal("pluginStaged", (json: string) => {
    let s: PluginStage;
    try {
      s = typeof json === "string" ? JSON.parse(json) : json;
    } catch {
      return;
    }
    if (!waiting.current || s.rid !== waiting.current) {
      if (s.token) rpc("discardPlugin", s.token);
      return;
    }
    waiting.current = "";
    setSt(s);
  });

  const close = () => {
    if (st?.token) rpc("discardPlugin", st.token);
    waiting.current = "";
    setPending(null);
    setSt(null);
  };
  const install = async () => {
    if (!st?.token) return;
    setBusy(true);
    try {
      await rpc("commitPlugin", st.token, JSON.stringify(changedValues(st.detail?.inputs || [], values)));
    } finally {
      setBusy(false);
      waiting.current = "";
      setPending(null);
      setSt(null);
    }
  };

  const open = pending !== null || st !== null;
  const d = st?.detail || null;
  const cmds = d ? [
    ...d.mcp.filter((m) => m.transport === "stdio").map((m) => ({ k: "m:" + m.name, label: t(lang, `连接器 ${m.name}`, `Connector ${m.name}`), cmd: m.command })),
    ...d.hooks.map((h, i) => ({ k: "h:" + i, label: hookText(lang, h) + (h.matcher ? ` (${h.matcher})` : ""), cmd: h.command })),
  ] : [];
  const urls = d ? d.mcp.filter((m) => m.transport !== "stdio") : [];
  const missing = d ? missingRequired(d.inputs, values) : [];

  return (
    <Modal open={open} onClose={close} width={540} className="pi"
      title={d ? t(lang, `安装「${d.name}」？`, `Install “${d.name}”?`) : st?.error ? t(lang, "无法获取插件", "Couldn't fetch the plugin") : t(lang, "正在获取…", "Fetching…")}
      subtitle={!d && !st?.error ? pending : undefined}
      footer={<>
        <Button size="sm" variant="secondary" onClick={close}>{d ? t(lang, "取消", "Cancel") : t(lang, "关闭", "Close")}</Button>
        {d && <Button size="sm" variant="primary" disabled={busy || !st?.token} onClick={install}>
          {busy ? <Spinner size={12} /> : null}{st?.replaces ? t(lang, "更新", "Update") : t(lang, "安装", "Install")}
        </Button>}
      </>}>
      {!st ? (
        <div className="pi-wait"><Spinner size={18} /><span>{t(lang, "正在下载并检查插件内容…", "Downloading and checking the plugin…")}</span></div>
      ) : st.error && !d ? (
        <div className="kit-note is-danger pi-err">{st.error}</div>
      ) : d ? (
        <div className="pi-body">
          <div className="pi-head">
            <PluginIcon icon={d.icon} name={d.name} size={44} />
            <div className="pi-head-main">
              <div className="pi-name"><span>{d.name}</span><TrustCheck trust={d.trust} /><VerifyBadge v={d.verify} />{d.version && <span className="pg-tag">v{d.version}</span>}</div>
              <div className="pi-src">{sourceText(lang, d.source, d.repository)}</div>
            </div>
          </div>
          {d.description && <p className="pi-desc">{d.description}</p>}
          <div className="pi-facts">
            <span><b>{trustLabel(lang, d.trust)}</b> · {trustHint(lang, d.trust)}</span>
            {d.skills.length > 0 && <span>{t(lang, `包含 ${d.skills.length} 个 Skill`, `Contains ${d.skills.length} skill${d.skills.length === 1 ? "" : "s"}`)}</span>}
            {d.kinds.includes("app") && d.tools > 0 && <span>{t(lang, `提供 ${d.tools} 个工具`, `Adds ${d.tools} tools`)}</span>}
            {st.replaces && <span className="pi-replace">{t(lang, `将替换已安装的 v${st.replaces}`, `Replaces the installed v${st.replaces}`)}</span>}
          </div>
          {st.error && <div className="kit-note is-danger">{st.error}</div>}
          {d.runs_commands && cmds.length > 0 && (
            <div className="kit-note is-warn pi-warn">
              <div className="pi-warn-title"><Terminal />{t(lang, "这个插件会在你的电脑上运行以下命令：", "This plugin will run these commands on your computer:")}</div>
              {cmds.map((c) => (
                <div key={c.k} className="pi-cmd">
                  <div className="pi-cmd-label">{c.label}</div>
                  <code>{c.cmd}</code>
                </div>
              ))}
              <div className="pi-warn-foot">{t(lang, "只安装你信任的插件。", "Only install plugins you trust.")}</div>
            </div>
          )}
          {urls.length > 0 && (
            <div className="kit-note pi-warn">
              <div className="pi-warn-title"><Globe />{t(lang, "会连接以下网络服务：", "Connects to these network services:")}</div>
              {urls.map((m) => <div key={m.name} className="pi-cmd"><div className="pi-cmd-label">{m.name}</div><code>{m.command}</code></div>)}
            </div>
          )}
          {d.inputs.length > 0 && (
            <div className="pi-setup">
              <div className="pi-warn-title">{t(lang, "这个连接器需要你的 key：", "This connector needs your key:")}</div>
              <InputsForm inputs={d.inputs} values={values} onChange={setValues} />
              <div className="kit-muted pd-small">
                {missing.length
                  ? t(lang, "也可以先安装，之后在插件详情页填写；填好之前连接器不会启动。", "You can also install now and fill these in later on the plugin page; the connector won't start until then.")
                  : t(lang, "保存在本机，按 Windows 账户加密。", "Stored on this computer, encrypted to your Windows account.")}
              </div>
            </div>
          )}
          {urls.some((m) => m.oauth) && (
            <div className="kit-note">{t(lang, "安装后在插件详情页点“登录”，用浏览器授权你的账号。", "After installing, click Sign in on the plugin page to authorize your account in the browser.")}</div>
          )}
          {!d.runs_commands && urls.length === 0 && !(d.kinds.includes("app") && d.tools > 0) && (
            <div className="kit-note">{t(lang, "只包含文本 Skill，不运行代码。", "Text skills only — runs no code.")}</div>
          )}
        </div>
      ) : null}
    </Modal>
  );
}
