// 轻量弹窗：确认 / 信息 / 更新 / API Key / 自定义 Provider（旧入口）/ 字号 / 上下文用量 / Houdini 实例。
// 对应 QML：ActionDialog、FontPopup、TokenPopup、HoudiniPicker 的菜单部分。
import { useEffect, useRef, useState } from "react";
import { Check, Copy, Eye, EyeOff, ExternalLink, Monitor, Plus, RefreshCw } from "lucide-react";
import { Button, IconButton, Spinner, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Field, Modal, Progress, Segmented, TextInput, fmtK } from "./kit";
import { openDialog, rpc, rpcSafe } from "./rpc";

/* ---------------- confirm ---------------- */

export interface ConfirmReq { title: string; body: string; token: string }

const DANGER_RE = /删除|移除|退出|关闭|清空|撤销|delete|remove|log ?out|sign ?out|close|clear|discard/i;

export function ConfirmDialog({ req, onDone }: { req: ConfirmReq | null; onDone: () => void }) {
  const lang = useLang();
  const settled = useRef(false);
  useEffect(() => {
    settled.current = false;
  }, [req?.token]);
  if (!req) return null;
  const danger = DANGER_RE.test(req.title);
  const cancel = () => {
    if (!settled.current) {
      settled.current = true;
      rpc("cancelDialogConfirm", req.token).catch(() => {});
    }
    onDone();
  };
  const accept = () => {
    settled.current = true;
    rpc("acceptDialogConfirm", req.token).catch(() => {});
    onDone();
  };
  return (
    <Modal open onClose={cancel} title={req.title} width={440} closeLabel={t(lang, "取消", "Cancel")}
      footer={(
        <>
          <Button variant="ghost" onClick={cancel}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant={danger ? "danger" : "primary"} onClick={accept} autoFocus>
            {danger ? t(lang, "确定", "Confirm") : t(lang, "继续", "Continue")}
          </Button>
        </>
      )}>
      <div className="dlg-prose">{req.body}</div>
    </Modal>
  );
}

/* ---------------- info / update ---------------- */

export function InfoDialog({ req, onClose, update }: {
  req: { title: string; body: string } | null; onClose: () => void; update?: boolean;
}) {
  const lang = useLang();
  const state = useCtl<string>("updateState") || "";
  const progress = useCtl<number>("updateProgress") || 0;
  const [copied, setCopied] = useState(false);
  if (!req) return null;
  const copy = () => {
    rpc("copyToClipboard", req.body).catch(() => navigator.clipboard?.writeText(req.body));
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };
  const busy = state === "downloading" || state === "installing" || state === "waiting";
  return (
    <Modal open onClose={onClose} title={req.title} width={update ? 520 : 480}
      footer={(
        <>
          <div className="kit-foot-left">
            <Button variant="ghost" size="sm" onClick={copy}>
              {copied ? <Check size={13} /> : <Copy size={13} />}
              {copied ? t(lang, "已复制", "Copied") : t(lang, "复制", "Copy")}
            </Button>
          </div>
          {update ? (
            <>
              <Button variant="ghost" onClick={onClose}>{t(lang, "稍后", "Later")}</Button>
              {state === "available" && (
                <Button variant="primary" onClick={() => {
                  rpc("startUpdate").catch(() => {});
                  onClose();
                }}>{t(lang, "立即更新", "Update now")}</Button>
              )}
              {state === "staged" && (
                <Button variant="primary" onClick={() => {
                  rpc("startUpdate").catch(() => {});
                  onClose();
                }}>{t(lang, "立即重启更新", "Restart to update")}</Button>
              )}
            </>
          ) : (
            <Button variant="primary" onClick={onClose} autoFocus>{t(lang, "关闭", "Close")}</Button>
          )}
        </>
      )}>
      {update && busy && (
        <div className="dlg-update-progress">
          <Progress value={progress / 100} />
          <span className="kit-muted">{progress}%</span>
        </div>
      )}
      <div className={cx("dlg-prose", "dlg-scroll", update && "is-notes")}>{req.body}</div>
    </Modal>
  );
}

/* ---------------- API key ---------------- */

export function ApiKeyDialog({ provider, onClose }: { provider: string | null; onClose: () => void }) {
  const lang = useLang();
  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setKey("");
    setShow(false);
  }, [provider]);
  if (provider === null) return null;
  const meshy = provider === "meshy";
  const submit = async () => {
    if (!key.trim()) return;
    setBusy(true);
    const ok = await rpcSafe<boolean>(false, "submitApiKey", provider, key.trim());
    setBusy(false);
    if (ok) onClose();
  };
  return (
    <Modal open onClose={onClose} width={460}
      title={meshy ? t(lang, "连接 Meshy 账号", "Connect Meshy") : `API Key · ${provider}`}
      subtitle={meshy
        ? t(lang, "填入 Meshy 账号的 API Key 即完成登录，资产库与余额会自动同步。", "Paste your Meshy API key to sign in; library and credits sync automatically.")
        : t(lang, "Key 只保存在这台电脑上，用于调用该供应商的接口。", "The key is stored only on this computer and used for this provider's API.")}
      footer={(
        <>
          {meshy && (
            <div className="kit-foot-left">
              <button className="kit-link" onClick={() => rpc("openMeshy", "apikey")}>
                {t(lang, "获取 API Key", "Get an API key")} <ExternalLink />
              </button>
            </div>
          )}
          <Button variant="ghost" onClick={onClose}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant="primary" disabled={!key.trim() || busy} onClick={submit}>
            {busy && <Spinner size={12} />}{t(lang, "保存", "Save")}
          </Button>
        </>
      )}>
      <Field label="API Key">
        <div className="dlg-secret">
          <TextInput mono autoFocus type={show ? "text" : "password"} value={key} placeholder={meshy ? "msy_..." : "sk-..."}
            onChange={(e) => setKey(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} />
          <IconButton size="sm" icon={show ? <EyeOff /> : <Eye />} label={show ? t(lang, "隐藏", "Hide") : t(lang, "显示", "Show")}
            onClick={() => setShow((s) => !s)} />
        </div>
      </Field>
    </Modal>
  );
}

/* ---------------- custom provider (旧单一入口：openCustomProviderDialog) ---------------- */

export interface CustomReq { url: string; key: string; model: string; anthropic: boolean; context: string; vision: boolean }

export function CustomProviderDialog({ req, onClose }: { req: CustomReq | null; onClose: () => void }) {
  const lang = useLang();
  const [f, setF] = useState<CustomReq | null>(req);
  const submitted = useRef(false);
  useEffect(() => {
    setF(req);
    submitted.current = false;
  }, [req]);
  if (!req || !f) return null;
  const close = () => {
    if (!submitted.current) rpc("cancelCustomProvider").catch(() => {});
    onClose();
  };
  const submit = async () => {
    const ok = await rpcSafe<boolean>(false, "submitCustomProvider", f.url, f.key, f.model, f.anthropic, f.context, f.vision);
    if (ok) {
      submitted.current = true;
      onClose();
    }
  };
  const set = (p: Partial<CustomReq>) => setF((x) => (x ? { ...x, ...p } : x));
  return (
    <Modal open onClose={close} width={500} title={t(lang, "自定义 Provider", "Custom provider")}
      subtitle={t(lang, "OpenAI 或 Anthropic 兼容的接口。要管理多个供应商，请到设置 › 模型与供应商。", "Any OpenAI- or Anthropic-compatible endpoint. Manage several providers in Settings › Models.")}
      footer={(
        <>
          <div className="kit-foot-left">
            <button className="kit-link" onClick={() => {
              close();
              openDialog("settings", { page: "models" });
            }}>{t(lang, "打开供应商管理", "Open provider manager")}</button>
          </div>
          <Button variant="ghost" onClick={close}>{t(lang, "取消", "Cancel")}</Button>
          <Button variant="primary" onClick={submit}>{t(lang, "提交", "Submit")}</Button>
        </>
      )}>
      <div className="dlg-form">
        <Field label="API URL"><TextInput mono value={f.url} placeholder="https://api.example.com/v1" onChange={(e) => set({ url: e.target.value })} /></Field>
        <Field label="API Key"><TextInput mono type="password" value={f.key} placeholder="optional" onChange={(e) => set({ key: e.target.value })} /></Field>
        <div className="dlg-form-2">
          <Field label={t(lang, "模型", "Model")}><TextInput mono value={f.model} placeholder="model-name" onChange={(e) => set({ model: e.target.value })} /></Field>
          <Field label={t(lang, "上下文窗口", "Context window")}><TextInput mono value={f.context} placeholder="128000" onChange={(e) => set({ context: e.target.value })} /></Field>
        </div>
        <div className="dlg-form-2">
          <Field label={t(lang, "协议", "Protocol")}>
            <Segmented value={f.anthropic ? "a" : "o"} onChange={(k) => set({ anthropic: k === "a" })}
              options={[{ key: "o", label: "OpenAI" }, { key: "a", label: "Anthropic" }]} />
          </Field>
          <Field label={t(lang, "图片输入", "Image input")}>
            <Segmented value={f.vision ? "y" : "n"} onChange={(k) => set({ vision: k === "y" })}
              options={[{ key: "y", label: t(lang, "支持", "Yes") }, { key: "n", label: t(lang, "不支持", "No") }]} />
          </Field>
        </div>
      </div>
    </Modal>
  );
}

/* ---------------- font size ---------------- */

export function FontDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const scale = useCtl<number>("fontScale") || 1;
  if (!open) return null;
  return (
    <Modal open onClose={onClose} width={380} title={t(lang, "字号", "Text size")}
      footer={(
        <>
          <Button variant="ghost" onClick={() => rpc("setFontScale", 1)}>{t(lang, "重置", "Reset")}</Button>
          <Button variant="primary" onClick={onClose}>{t(lang, "完成", "Done")}</Button>
        </>
      )}>
      <FontScaleControl scale={scale} />
      <p className="dlg-font-sample">{t(lang, "预览：把山体噪声的振幅调到 120，再加一层热侵蚀。", "Preview: raise the mountain noise amplitude to 120 and add thermal erosion.")}</p>
    </Modal>
  );
}

export function FontScaleControl({ scale }: { scale: number }) {
  const [v, setV] = useState(scale);
  useEffect(() => setV(scale), [scale]);
  return (
    <div className="dlg-scale">
      <span className="dlg-scale-a is-sm">A</span>
      <input type="range" min={0.7} max={1.6} step={0.05} value={v} className="dlg-range"
        style={{ ["--pct" as any]: `${((v - 0.7) / 0.9) * 100}%` }}
        onChange={(e) => {
          const n = Number(e.target.value);
          setV(n);
          rpc("setFontScale", n).catch(() => {});
        }} />
      <span className="dlg-scale-a is-lg">A</span>
      <span className="dlg-scale-val">{Math.round(v * 100)}%</span>
    </div>
  );
}

/* ---------------- token / context usage ---------------- */

interface TokenStats {
  requests?: number; input?: number; output?: number; reasoning?: number; cache_read?: number; cache_write?: number;
  cache_miss?: number; total?: number; avg_per_request?: number; ctx_used?: number; ctx_limit?: number; ctx_pct?: number;
  ctx_actual?: number; cache_hit_rate?: number; model?: string; has_breakdown?: boolean;
  bd_messages?: number; bd_system?: number; bd_tools?: number; bd_skills?: number; bd_memory?: number; bd_buffer?: number;
  bd_free?: number; bd_tools_n?: number; bd_skills_n?: number; bd_memory_n?: number; bd_agents_n?: number; until_compact?: number;
}

const pctText = (x: number) => {
  const p = Math.max(0, Math.min(1, x || 0)) * 100;
  return p > 0 && p < 1 ? p.toFixed(1) + "%" : Math.round(p) + "%";
};

export function TokenDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const [st, setSt] = useState<TokenStats | null>(null);
  const tokenText = useCtl<string>("tokenText");
  useEffect(() => {
    if (!open) return;
    rpcSafe<TokenStats>({}, "tokenStats").then(setSt);
  }, [open, tokenText]);
  if (!open) return null;
  const s = st || {};
  const limit = Math.max(1, s.ctx_limit || 1);
  const rows = [
    { k: t(lang, "消息", "Messages"), v: s.bd_messages || 0, c: "seg-1" },
    { k: t(lang, "MCP 工具", "MCP tools"), v: s.bd_tools || 0, c: "seg-2" },
    { k: t(lang, "系统提示词", "System prompt"), v: s.bd_system || 0, c: "seg-3" },
    { k: "Skills", v: s.bd_skills || 0, c: "seg-4" },
    { k: t(lang, "记忆文件", "Memory files"), v: s.bd_memory || 0, c: "seg-5" },
    { k: t(lang, "自动压缩缓冲", "Autocompact buffer"), v: s.bd_buffer || 0, c: "seg-6" },
    { k: t(lang, "可用空间", "Free space"), v: s.bd_free || 0, c: "seg-free" },
  ];
  const counts = [
    { k: t(lang, "MCP 工具", "MCP tools"), v: s.bd_tools_n || 0 },
    { k: "Skills", v: s.bd_skills_n || 0 },
    { k: t(lang, "记忆文件", "Memory files"), v: s.bd_memory_n || 0 },
    { k: t(lang, "自定义智能体", "Custom agents"), v: s.bd_agents_n || 0 },
  ];
  const usage = [
    { k: t(lang, "请求数", "Requests"), v: String(s.requests || 0) },
    { k: t(lang, "输入", "Input"), v: fmtK(s.input) },
    { k: t(lang, "输出", "Output"), v: fmtK(s.output) },
    { k: t(lang, "推理", "Reasoning"), v: fmtK(s.reasoning) },
    { k: t(lang, "缓存读取", "Cache read"), v: fmtK(s.cache_read) },
    { k: t(lang, "缓存写入", "Cache write"), v: fmtK(s.cache_write) },
    { k: t(lang, "缓存命中率", "Cache hit rate"), v: pctText(s.cache_hit_rate || 0) },
    { k: t(lang, "平均每次", "Avg / request"), v: fmtK(s.avg_per_request) },
  ];
  return (
    <Modal open onClose={onClose} width={560} title={t(lang, "上下文窗口", "Context window")}
      subtitle={s.model ? <span className="kit-mono">{s.model}</span> : undefined}
      footer={(
        <>
          <div className="kit-foot-left kit-muted">
            {fmtK(s.until_compact)} {t(lang, "后自动压缩", "until auto-compact")}
          </div>
          <Button variant="secondary" onClick={() => {
            onClose();
            rpc("menuAction", "optimize").catch(() => {});
          }}>{t(lang, "压缩会话", "Compact now")}</Button>
        </>
      )}>
      {!st ? <div className="dlg-center"><Spinner /></div> : (
        <div className="tok">
          <div className="tok-head">
            <span className="tok-big">{fmtK(s.ctx_used)} <span className="kit-muted">/ {fmtK(s.ctx_limit)}</span></span>
            <span className="tok-pct">{pctText(s.ctx_pct || 0)}</span>
          </div>
          {(s.ctx_actual || 0) > 0 && (
            <div className="tok-sub">{t(lang, "最近请求实际", "Last request actual")} {fmtK(s.ctx_actual)}</div>
          )}
          <div className="tok-bar">
            {rows.filter((r) => r.c !== "seg-free").map((r) => r.v > 0 && (
              <div key={r.k} className={cx("tok-seg", r.c)} style={{ width: `${(r.v / limit) * 100}%` }} />
            ))}
          </div>
          {s.has_breakdown !== false && (
            <div className="tok-legend">
              {rows.map((r) => (
                <div key={r.k} className={cx("tok-li", r.v <= 0 && "is-zero")}>
                  <span className={cx("tok-dot", r.c)} />
                  <span className="tok-k">{r.k}</span>
                  <span className="tok-v">{fmtK(r.v)}</span>
                  <span className="tok-p">{pctText(r.v / limit)}</span>
                </div>
              ))}
            </div>
          )}
          <div className="tok-counts">
            {counts.map((c) => (
              <div key={c.k} className="tok-count"><span>{c.k}</span><b>{c.v}</b></div>
            ))}
          </div>
          <div className="tok-usage-title">{t(lang, "本会话用量", "Session usage")}</div>
          <div className="tok-usage">
            {usage.map((u) => (
              <div key={u.k} className="tok-stat"><span>{u.k}</span><b>{u.v}</b></div>
            ))}
          </div>
          <div className="tok-total">
            <span>{t(lang, "总计", "Total")}</span>
            <b>{(s.total || 0).toLocaleString()} tokens</b>
          </div>
        </div>
      )}
    </Modal>
  );
}

/* ---------------- Houdini instance picker ---------------- */

interface InstItem { label?: string; val?: string; checked?: boolean; sep?: boolean }

export function HoudiniPickerDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const lang = useLang();
  const count = useCtl<number>("houdiniInstanceCount");
  const label = useCtl<string>("activeInstanceLabel");
  const [items, setItems] = useState<InstItem[]>([]);
  const [scanning, setScanning] = useState(false);
  useEffect(() => {
    if (!open) return;
    rpcSafe<InstItem[]>([], "houdiniInstanceItems").then((x) => {
      setItems(x);
      setScanning(false);
    });
  }, [open, count, label]);
  if (!open) return null;
  const real = items.filter((i) => !i.sep && i.val && /^\d+$/.test(i.val));
  return (
    <Modal open onClose={onClose} width={460} title={t(lang, "Houdini 实例", "Houdini instances")}
      subtitle={t(lang, "选择 Agent 要操作的 Houdini 会话。", "Pick the Houdini session the agent should drive.")}
      footer={(
        <>
          <div className="kit-foot-left">
            <Button variant="ghost" size="sm" onClick={() => {
              setScanning(true);
              rpc("selectHoudiniInstance", "__refresh__").catch(() => {});
              window.setTimeout(() => setScanning(false), 2500);
            }}>{scanning ? <Spinner size={12} /> : <RefreshCw size={13} />}{t(lang, "刷新", "Rescan")}</Button>
          </div>
          <Button variant="secondary" onClick={() => {
            rpc("selectHoudiniInstance", "__launch__").catch(() => {});
            onClose();
          }}><Plus size={14} />{t(lang, "启动另一个 Houdini", "Launch another Houdini")}</Button>
        </>
      )}>
      {real.length === 0 ? (
        <div className="kit-note">{t(lang, "没有已连接的 Houdini 实例。打开 Houdini 并加载 Agent 插件后点刷新。", "No Houdini instance connected. Open Houdini with the agent plugin, then rescan.")}</div>
      ) : (
        <div className="kit-list">
          {real.map((i) => (
            <button key={i.val} className={cx("kit-item", "dlg-pick", i.checked && "is-on")} onClick={() => {
              rpc("selectHoudiniInstance", i.val).catch(() => {});
              onClose();
            }}>
              <Monitor size={16} className="kit-muted" />
              <span className="kit-item-main"><span className="kit-item-title"><span>{i.label}</span></span>
                <span className="kit-item-meta">:{i.val}</span></span>
              {i.checked && <Badge tone="ok">{t(lang, "当前", "Active")}</Badge>}
            </button>
          ))}
        </div>
      )}
    </Modal>
  );
}

