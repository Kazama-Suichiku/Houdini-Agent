// 连接器（MCP）相关：实测标记、key 填写表单、连接状态 + 测试 / 登录。
import { useState } from "react";
import { CircleAlert, CircleCheck, CircleDashed, ExternalLink, KeyRound, LogIn, LogOut, RefreshCw } from "lucide-react";
import { t, useLang, useSignal } from "../../hooks";
import { Button, Spinner, Tooltip, cx } from "../ui";
import { Field, TextInput } from "../dialogs/kit";
import { rpc } from "../dialogs/rpc";
import type { Lang } from "./parts";
import type { PluginDetail, PluginInput, PluginServerState, PluginServersResult, Verify } from "./types";

/* ---------------- 实测标记 ---------------- */

export function verifyLabel(lang: Lang, v: Verify) {
  switch (v.status) {
    case "connected": return t(lang, "已验证", "Verified");
    case "needs_key": return t(lang, "需 key 验证", "Needs key to verify");
    case "needs_account": return t(lang, "登录即用", "Sign in to use");
    case "needs_approval": return t(lang, "需服务方审批", "Needs provider approval");
    case "needs_app": return t(lang, "需先打开软件", "Needs the app open");
    case "unverified": return t(lang, "未验证", "Unverified");
    default: return "";
  }
}

export function verifyHint(lang: Lang, v: Verify) {
  const note = lang === "en" ? (v.note_en || v.note) : v.note;
  const base = (() => {
    switch (v.status) {
      case "connected": return t(lang,
        `${v.date || ""} 实际连接测试通过${v.tools ? `，列出 ${v.tools} 个工具` : ""}。`,
        `Connection tested on ${v.date || "?"}${v.tools ? `: ${v.tools} tools listed` : ""}.`);
      case "needs_key": return t(lang, "能启动，但要你自己的 API key 才能完整测试。安装时填 key 后可在详情页点“测试连接”。",
        "Starts, but needs your own API key to finish testing. Fill the key when installing, then use Test connection.");
      case "needs_account": return t(lang,
        `${v.date || ""} 实测：服务器在线，自动注册客户端和授权页都通过，登录你自己的账号就能用。安装后在详情页登录。`,
        `Tested on ${v.date || "?"}: the server is up and client registration and the sign-in page both work; sign in with your own account to use it. Sign in from the details page after installing.`);
      case "needs_approval": return t(lang,
        "服务器在线，但服务方只接受预先审核过的应用（不支持自动注册客户端），Houdini Agent 还没获得授权，暂时登录不了。",
        "The server is up, but the provider only accepts pre-approved apps (no automatic client registration); Houdini Agent isn't approved yet, so sign-in won't work for now.");
      case "needs_app": return t(lang, "服务器在你的软件里，打开软件并启动它的 MCP 服务器后才能连上（目录收录时没有这个软件，未能测完）。",
        "The server runs inside your app; it connects once the app is open with its MCP server started (not fully tested when listed).");
      case "unverified": return t(lang, "只是从公开目录收录，没有经过连接测试。只安装你信任的来源。",
        "Listed from a public registry, not connection-tested. Only install sources you trust.");
      default: return "";
    }
  })();
  return note ? `${base} ${note}` : base;
}

export function VerifyBadge({ v, compact }: { v: Verify; compact?: boolean }) {
  const lang = useLang();
  if (v.status === "builtin" || v.status === "na") return null;
  const Icon = v.status === "connected" ? CircleCheck : v.status === "unverified" ? CircleDashed
    : v.status === "needs_account" ? LogIn : v.status === "needs_approval" ? CircleAlert : KeyRound;
  return (
    <Tooltip label={verifyHint(lang, v)}>
      <span className={cx("pg-verify", `is-${v.status}`, compact && "is-compact")}>
        <Icon />{!compact && verifyLabel(lang, v)}
      </span>
    </Tooltip>
  );
}

/* ---------------- key 表单 ---------------- */

export type InputValues = Record<string, string>;

export function InputsForm({ inputs, values, onChange }: {
  inputs: PluginInput[]; values: InputValues; onChange: (v: InputValues) => void;
}) {
  const lang = useLang();
  return (
    <div className="pc-inputs">
      {inputs.map((i) => {
        const placeholder = i.set
          ? (i.secret ? t(lang, `已保存 ${i.hint || "••••"}，留空不变`, `Saved ${i.hint || "••••"} — leave blank to keep`) : i.placeholder)
          : i.from_env ? t(lang, "已从环境变量读取，留空不变", "Read from environment — leave blank to keep") : i.placeholder;
        return (
          <Field key={i.key} label={<span className="pc-input-label">
            {i.label}{i.required ? <span className="pc-req">*</span> : <span className="kit-muted">{t(lang, "（可选）", " (optional)")}</span>}
            {i.url && <button type="button" className="kit-link pc-getkey" onClick={(e) => { e.preventDefault(); rpc("openExternalUrl", i.url); }}>
              {t(lang, "去获取", "Get one")}<ExternalLink /></button>}
          </span>} hint={i.description || undefined}>
            <TextInput mono type={i.secret ? "password" : "text"} autoComplete="off" placeholder={placeholder}
              value={values[i.key] ?? (i.secret ? "" : i.value)}
              onChange={(e) => onChange({ ...values, [i.key]: e.target.value })} />
          </Field>
        );
      })}
    </div>
  );
}

/** 填了的值（机密项留空 = 不改）；非机密项清空 = 清掉 */
export function changedValues(inputs: PluginInput[], values: InputValues): InputValues {
  const out: InputValues = {};
  for (const i of inputs) {
    if (!(i.key in values)) continue;
    const v = values[i.key].trim();
    if (i.secret && !v) continue;
    out[i.key] = v;
  }
  return out;
}

export function missingRequired(inputs: PluginInput[], values: InputValues) {
  return inputs.filter((i) => i.required && !i.set && !i.from_env && !(values[i.key] || "").trim());
}

/** 已安装插件详情页里的「配置」块 */
export function SetupBlock({ d }: { d: PluginDetail }) {
  const lang = useLang();
  const [values, setValues] = useState<InputValues>({});
  const [busy, setBusy] = useState(false);
  const changed = changedValues(d.inputs, values);
  const dirty = Object.keys(changed).length > 0;
  const missing = missingRequired(d.inputs, values);
  const save = async () => {
    setBusy(true);
    try {
      await rpc("setPluginInputs", d.id, JSON.stringify(changed));
      setValues({});
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="pd-block">
      <h3 className="pd-block-title">{t(lang, "配置", "Setup")}</h3>
      {missing.length > 0 && (
        <div className="kit-note is-warn pc-gap">
          {t(lang, `还需要填写：${missing.map((m) => m.label).join("、")}。填好之前这个插件的连接器不会启动。`,
            `Still needed: ${missing.map((m) => m.label).join(", ")}. Its connectors won't start until you fill them in.`)}
        </div>
      )}
      <InputsForm inputs={d.inputs} values={values} onChange={setValues} />
      <div className="pc-actions">
        <span className="kit-muted pd-small">{t(lang, "保存在本机，按 Windows 账户加密。", "Stored on this computer, encrypted to your Windows account.")}</span>
        <span className="pg-toolbar-gap" />
        <Button size="sm" variant="primary" disabled={!dirty || busy} onClick={save}>
          {busy && <Spinner size={12} />}{t(lang, "保存", "Save")}
        </Button>
      </div>
    </section>
  );
}

/* ---------------- 连接状态 ---------------- */

function statusText(lang: Lang, s: PluginServerState) {
  switch (s.status) {
    case "已连接": return t(lang, `已连接 · ${s.tools.length} 个工具`, `Connected · ${s.tools.length} tools`);
    case "需要登录": return t(lang, "需要登录", "Sign-in required");
    case "需要配置": return t(lang, "需要填写配置", "Setup required");
    case "失败": return t(lang, "连接失败", "Failed");
    case "已禁用": return t(lang, "已禁用", "Disabled");
    default: return t(lang, "未连接", "Not connected");
  }
}

function statusTone(s: PluginServerState) {
  if (s.status === "已连接") return "ok";
  if (s.status === "失败") return "danger";
  if (s.status === "需要登录" || s.status === "需要配置") return "warn";
  return "muted";
}

let seq = 0;

export function ServersBlock({ d }: { d: PluginDetail }) {
  const lang = useLang();
  const [live, setLive] = useState<PluginServerState[] | null>(null);
  const [busy, setBusy] = useState<string>("");       // "" | "test" | 服务器名（登录中）
  const [rid, setRid] = useState("");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  useSignal("pluginServers", (json: string) => {
    let r: PluginServersResult;
    try {
      r = typeof json === "string" ? JSON.parse(json) : json;
    } catch {
      return;
    }
    if (r.pid !== d.id || r.rid !== rid) return;
    setLive(r.servers);
    setErr(r.error);
    setBusy("");
  });

  const start = (what: string, method: string, ...args: string[]) => {
    const id = `${Date.now().toString(36)}-${++seq}`;
    setRid(id);
    setBusy(what);
    setErr("");
    rpc(method, ...args, id).catch((e) => { setBusy(""); setErr(String(e?.message || e)); });
  };
  const servers = live || d.servers;
  if (!servers.length) return null;

  return (
    <section className="pd-block">
      <div className="pc-head">
        <h3 className="pd-block-title">{t(lang, "连接状态", "Connection")}</h3>
        <span className="pg-toolbar-gap" />
        <Button size="sm" variant="secondary" disabled={!!busy || !d.enabled} onClick={() => start("test", "testPluginServers", d.id)}>
          {busy === "test" ? <Spinner size={12} /> : <RefreshCw size={13} />}{t(lang, "测试连接", "Test connection")}
        </Button>
      </div>
      {!d.enabled && <div className="kit-note pc-gap">{t(lang, "插件已停用，启用后才会连接。", "The plugin is disabled; enable it to connect.")}</div>}
      {err && <div className="kit-note is-danger pc-gap">{err}</div>}
      <div className="pd-list">
        {servers.map((s) => (
          <div key={s.name} className="pd-item">
            <div className="pd-item-head">
              <span className="pd-item-name">{s.name}</span>
              <span className={cx("kit-badge", `is-${statusTone(s)}`)}>
                {s.status === "已连接" ? <CircleCheck size={12} /> : s.status === "失败" ? <CircleAlert size={12} /> : null}
                {statusText(lang, s)}
              </span>
              {s.server && <span className="kit-muted pd-small">{s.server}</span>}
              <span className="pg-toolbar-gap" />
              {s.oauth && (s.signed_in ? (
                <Button size="sm" variant="ghost" onClick={() => rpc("logoutMcpServer", d.id, s.name)}><LogOut size={13} />{t(lang, "退出登录", "Sign out")}</Button>
              ) : busy === s.name ? (
                <Button size="sm" variant="secondary" onClick={() => rpc("cancelMcpLogin", s.name)}>
                  <Spinner size={12} />{t(lang, "等待浏览器…取消", "Waiting for browser… Cancel")}</Button>
              ) : (s.status === "需要登录" || !s.signed_in) && d.enabled && (
                <Button size="sm" variant="primary" disabled={!!busy} onClick={() => start(s.name, "loginMcpServer", d.id, s.name)}>
                  <LogIn size={13} />{t(lang, "登录", "Sign in")}</Button>
              ))}
            </div>
            {s.status === "需要登录" && busy !== s.name && (
              <div className="kit-muted pd-small">{s.account
                ? t(lang, "点“登录”会打开浏览器完成授权，授权加密存到你的社区账号，换电脑登录账号后自动可用。",
                  "Sign in opens your browser to authorize; the grant is stored encrypted in your community account and follows you to other computers.")
                : t(lang, "点“登录”会打开浏览器完成授权，token 加密保存在本机。",
                  "Sign in opens your browser to authorize; the token is stored encrypted on this computer.")}</div>
            )}
            {(s.oauth || d.inputs.length > 0) && (s.account === "authorized" ? (
              <div className="kit-muted pd-small">{s.status === "已连接"
                ? t(lang, "授权和 key 已存在社区账号里，换电脑或重装后登录账号自动可用。",
                  "Grants and keys are saved to your community account and come back after you sign in on another computer.")
                : t(lang, "社区账号里已有授权，这台电脑还没连上，点“测试连接”重试。",
                  "Your community account already has a grant; this computer hasn't connected yet. Try “Test connection”.")}</div>
            ) : s.account === "" && (
              <div className="kit-muted pd-small">{t(lang, "登录后同步：现在授权和 key 只存在这台电脑，登录社区账号后会存到账号，换电脑自动带上。",
                "Sign in to sync: grants and keys are only on this computer; sign in to your community account to carry them to other computers.")}</div>
            ))}
            {s.missing.length > 0 && <div className="kit-muted pd-small">{t(lang, "还没填写：", "Not filled in: ")}{s.missing.join(t(lang, "、", ", "))}</div>}
            {s.error && s.status === "失败" && <code className="pd-cmd pc-err">{s.error}</code>}
            {s.tools.length > 0 && (
              <button className="kit-link pd-small" onClick={() => setOpen(open === s.name ? null : s.name)}>
                {open === s.name ? t(lang, "收起工具", "Hide tools") : t(lang, `查看 ${s.tools.length} 个工具`, `Show ${s.tools.length} tools`)}
              </button>
            )}
            {open === s.name && <div className="pc-tools">{s.tools.map((x) => <code key={x}>{x}</code>)}</div>}
          </div>
        ))}
      </div>
      <div className="kit-muted pd-small pc-gap">
        {t(lang, "连接器的工具按需加载（tool_search），每次调用都要你确认。",
          "Connector tools load on demand (tool_search) and every call asks for your confirmation.")}
      </div>
    </section>
  );
}
