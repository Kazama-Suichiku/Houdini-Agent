// 设置：模型与供应商（内置 + 自定义供应商编辑器，对应 QML ProviderManager）/ 订阅 / 图片生成
import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, ChevronRight, ExternalLink, KeyRound, Plug, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { Button, IconButton, Spinner, Switch, cx } from "../ui";
import { useCtl } from "../../store";
import { t, useLang } from "../../hooks";
import { Badge, Field, Row, Section, Segmented, TextInput } from "../dialogs/kit";
import { rpc, useRpc } from "../dialogs/rpc";
import { onEvent } from "../../bridge";

const SUB_KEYS = ["codex", "claude_sub", "antigravity"];

interface Builtin { key: string; name: string; active: boolean; models: string[]; ready?: boolean }
interface CModel { name: string; context: number | string; vision: boolean }
interface Custom { id: string; name: string; base_url: string; api_key: string; anthropic: boolean; models: CModel[]; active: boolean; configured: boolean }
interface MeshyAcct { connected: boolean; key: string; balance: number }
interface MenuItem { label?: string; val?: string; checked?: boolean; sep?: boolean }

/* ---------------- 模型与供应商 ---------------- */

export function ModelsPage() {
  const lang = useLang();
  const provider = useCtl<string>("provider");
  const model = useCtl<string>("model");
  const refreshing = useCtl<boolean>("modelsRefreshing");
  const updatedAt = useCtl<string>("modelsUpdatedAt");
  const effortVal = useCtl<string>("reasoningEffort");
  const { data: builtins, reload: rb } = useRpc<Builtin[]>("builtinProviderItems", [], [], { deps: [provider, updatedAt, refreshing] });
  const { data: customs, reload: rc } = useRpc<Custom[]>("customProviderItems", [], [], { signals: ["customProvidersChanged"], deps: [provider] });
  const { data: efforts } = useRpc<MenuItem[]>("effortItems", [], [], { deps: [model, effortVal, lang] });
  const { data: provItems } = useRpc<MenuItem[]>("providerItems", [], [], { deps: [provider, lang], signals: ["subscriptionChanged"] });
  const { data: acct } = useRpc<MeshyAcct>("meshyAccount", [], { connected: false, key: "", balance: -1 }, { signals: ["meshyAccountChanged"] });
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState<Custom | null>(null);
  useEffect(() => {
    rb();
    rc();
  }, [lang]);

  if (editing) return <CustomEditor init={editing} onDone={() => {
    setEditing(null);
    rc();
  }} />;

  const notSigned = (k: string) => {
    const it = provItems.find((x) => x.val === k);
    return !!it && SUB_KEYS.includes(k) && (it.label || "").includes(" · ");
  };
  const nameOf = (b: Builtin) => (provItems.find((x) => x.val === b.key)?.label || "").split(" · ")[0] || b.name;
  const effortOpts = efforts.filter((e) => e.val).map((e) => ({ key: e.val!, label: e.label || e.val! }));

  return (
    <>
      <Section title={t(lang, "当前", "Current")}>
        {provider ? (
          <Row label={<span className="kit-mono">{model}</span>}
            desc={(builtins.filter((b) => b.key === provider).map(nameOf)[0]) || customs.find((c) => "custom:" + c.id === provider)?.name || provider} />
        ) : (
          <Row label={t(lang, "未选择", "None selected")}
            desc={t(lang, "在下面选一个供应商，或添加自定义供应商。", "Pick a provider below, or add a custom one.")} />
        )}
        {effortOpts.length > 0 && (
          <Row label={t(lang, "推理强度", "Reasoning effort")}
            desc={t(lang, "越高越周全，也越慢。", "Higher is more thorough and slower.")}>
            <Segmented size="sm" value={effortVal || ""} onChange={(k) => rpc("setReasoningEffort", k)} options={effortOpts} />
          </Row>
        )}
        <Row label={t(lang, "上下文上限", "Context limits")}
          desc={t(lang, "订阅默认给的窗口可能比实际能用的小，可以在配置文件里按模型改，保存后下一条消息生效。", "A subscription's default window can be smaller than what you can use. Set it per model in the config file; it applies from the next message.")}>
          <Button size="sm" variant="secondary" onClick={() => rpc("openContextLimitsFile")}>{t(lang, "打开配置文件", "Open config file")}</Button>
        </Row>
      </Section>

      <Section title={t(lang, "3D 生成", "3D generation")}>
        <div className="kit-list">
          <div className="st-prov">
            <div className="kit-item">
              <button className="st-prov-toggle" onClick={() => setOpen(open === "meshy" ? null : "meshy")} aria-label="expand">
                {open === "meshy" ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              </button>
              <div className="kit-item-main" onClick={() => setOpen(open === "meshy" ? null : "meshy")}>
                <div className="kit-item-title">
                  <span>Meshy</span>
                  {!acct.connected && <Badge>{t(lang, "未连接", "Not connected")}</Badge>}
                </div>
                <div className="kit-item-meta">
                  {acct.connected
                    ? (acct.balance >= 0 ? `${acct.balance} credits` : t(lang, "已连接", "Connected"))
                    : t(lang, "3D 生成与资产库", "3D generation and the asset library")}
                </div>
              </div>
              <div className="kit-item-actions">
                <Button size="sm" variant="secondary" onClick={() => rpc("openMeshyLogin")}><KeyRound size={13} />API Key</Button>
              </div>
            </div>
            {open === "meshy" && (
              <div className="st-prov-models st-prov-more">
                {acct.connected ? (
                  <>
                    <span className="kit-mono st-hint">{acct.key}</span>
                    <Button size="sm" variant="ghost" onClick={() => rpc("openMeshy", "pricing")}>{t(lang, "充值", "Top up")}<ExternalLink size={12} /></Button>
                    <Button size="sm" variant="ghost" onClick={() => rpc("meshyLogout")}>{t(lang, "退出", "Sign out")}</Button>
                  </>
                ) : (
                  <span className="st-hint">{t(lang, "点 API Key 填入 Meshy 账号的 Key（msy_ 开头）。", "Click API Key and paste your Meshy key (starts with msy_).")}</span>
                )}
              </div>
            )}
          </div>
        </div>
      </Section>

      <Section title={t(lang, "内置供应商", "Built-in providers")} actions={(
        <>
          <span className="st-hint is-inline">{updatedAt ? t(lang, `模型更新于 ${updatedAt}`, `Models updated ${updatedAt}`) : t(lang, "尚未自动刷新", "Not refreshed yet")}</span>
          <Button size="sm" variant="ghost" disabled={!!refreshing} onClick={() => rpc("refreshModels")}>
            {refreshing ? <Spinner size={12} /> : <RefreshCw size={13} />}{refreshing ? t(lang, "刷新中…", "Refreshing…") : t(lang, "刷新模型", "Refresh models")}
          </Button>
        </>
      )}>
        <div className="kit-list">
          {builtins.map((b) => {
            const sub = SUB_KEYS.includes(b.key);
            const isOpen = open === b.key;
            return (
              <div key={b.key} className={cx("st-prov", b.active && "is-active")}>
                <div className="kit-item">
                  <button className="st-prov-toggle" onClick={() => setOpen(isOpen ? null : b.key)} aria-label="expand">
                    {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </button>
                  <div className="kit-item-main" onClick={() => setOpen(isOpen ? null : b.key)}>
                    <div className="kit-item-title">
                      <span>{nameOf(b)}</span>
                      {b.active && <Badge tone="accent">{t(lang, "当前", "Current")}</Badge>}
                      {sub && notSigned(b.key) && <Badge>{t(lang, "未登录", "Signed out")}</Badge>}
                      {!sub && b.ready === false && <Badge>{t(lang, "未填 Key", "No key")}</Badge>}
                    </div>
                    <div className="kit-item-meta">{b.models.length} {t(lang, "个模型", "models")}</div>
                  </div>
                  <div className="kit-item-actions">
                    {!b.active && <Button size="sm" variant="ghost" onClick={() => rpc("selectProviderModel", b.key, "")}>{t(lang, "使用", "Use")}</Button>}
                    <Button size="sm" variant="secondary" onClick={() => rpc("openProviderApiKey", b.key)}>
                      {sub ? t(lang, "订阅登录", "Sign in") : <><KeyRound size={13} />API Key</>}
                    </Button>
                  </div>
                </div>
                {isOpen && (
                  <div className="st-prov-models">
                    {b.models.length === 0 && <span className="st-hint">{t(lang, "暂无模型，刷新后再看。", "No models yet; try refreshing.")}</span>}
                    {b.models.map((m) => (
                      <button key={m} className={cx("st-model-chip", b.active && m === model && "is-on")}
                        onClick={() => rpc("selectProviderModel", b.key, m)}>{m}</button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </Section>

      <Section title={t(lang, "自定义供应商", "Custom providers")} actions={(
        <Button size="sm" variant="secondary" onClick={() => setEditing({
          id: "", name: "", base_url: "", api_key: "", anthropic: false,
          models: [{ name: "", context: 128000, vision: false }], active: false, configured: false,
        })}><Plus size={13} />{t(lang, "添加供应商", "Add provider")}</Button>
      )}>
        {customs.length === 0 ? (
          <div className="st-hint">{t(lang, "还没有自定义供应商。任何 OpenAI / Anthropic 兼容接口都可以添加，每个可配多个模型。", "No custom providers yet. Add any OpenAI- or Anthropic-compatible endpoint, each with several models.")}</div>
        ) : (
          <div className="kit-list">
            {customs.map((c) => (
              <div key={c.id} className={cx("st-prov", c.active && "is-active")}>
                <div className="kit-item">
                  <span className={cx("st-dot", c.configured && "is-ok")} />
                  <div className="kit-item-main">
                    <div className="kit-item-title">
                      <span>{c.name}</span>
                      {c.active && <Badge tone="accent">{t(lang, "当前", "Current")}</Badge>}
                      <Badge>{c.anthropic ? "Anthropic" : "OpenAI"}</Badge>
                    </div>
                    <div className="kit-item-meta">{c.base_url} · {c.models.length} {t(lang, "个模型", "models")}</div>
                  </div>
                  <div className="kit-item-actions">
                    {!c.active && <Button size="sm" variant="ghost" onClick={() => rpc("selectProviderModel", "custom:" + c.id, "")}>{t(lang, "使用", "Use")}</Button>}
                    <Button size="sm" variant="secondary" onClick={() => setEditing(c)}>{t(lang, "编辑", "Edit")}</Button>
                  </div>
                </div>
                {c.active && c.models.length > 1 && (
                  <div className="st-prov-models">
                    {c.models.map((m) => (
                      <button key={m.name} className={cx("st-model-chip", m.name === model && "is-on")}
                        onClick={() => rpc("selectProviderModel", "custom:" + c.id, m.name)}>{m.name}</button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Section>
    </>
  );
}

function CustomEditor({ init, onDone }: { init: Custom; onDone: () => void }) {
  const lang = useLang();
  const [f, setF] = useState({ name: init.name, url: init.base_url, key: init.api_key, anthropic: init.anthropic });
  const [models, setModels] = useState<{ name: string; ctx: string; vis: boolean }[]>(
    (init.models.length ? init.models : [{ name: "", context: 128000, vision: false }]).map((m) => ({ name: m.name, ctx: String(m.context), vis: !!m.vision })));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const isNew = !init.id;
  const submit = async () => {
    setBusy(true);
    const payload = {
      id: init.id, name: f.name, base_url: f.url, api_key: f.key, anthropic: f.anthropic,
      models: models.filter((m) => m.name.trim()).map((m) => ({ name: m.name.trim(), context: parseInt(m.ctx) || 128000, vision: m.vis })),
    };
    let res: { ok?: boolean; error?: string } = {};
    try {
      res = (await rpc("saveCustomProvider", JSON.stringify(payload))) || {};
    } catch (e) {
      res = { ok: false, error: String(e) };
    }
    setBusy(false);
    if (res.ok) {
      rpc("showToast", t(lang, "已保存", "Saved")).catch(() => {});
      onDone();
    } else setErr(res.error || t(lang, "无效数据", "Invalid data"));
  };
  const setM = (i: number, p: Partial<{ name: string; ctx: string; vis: boolean }>) =>
    setModels((ms) => ms.map((m, j) => (j === i ? { ...m, ...p } : m)));

  // 测试连接：请求接口的 /models，列出对话模型供勾选（勾上 = 加到下面的模型列表）
  const [probe, setProbe] = useState<{ busy: boolean; error: string; list: CModel[] | null }>({ busy: false, error: "", list: null });
  const [pq, setPq] = useState("");
  const pending = useRef("");
  useEffect(() => onEvent((ev) => {
    const d = ev.data as any;
    if (ev.kind !== "signal" || d?.name !== "customProviderProbed") return;
    let r: any = {};
    try { r = JSON.parse(String(d.args?.[0] || "{}")); } catch { return; }
    if (!r.token || r.token !== pending.current) return;
    pending.current = "";
    const list: CModel[] = r.ok ? (r.models || []) : [];
    setProbe({ busy: false, error: r.ok ? "" : String(r.error || ""), list: r.ok ? list : null });
    setPq("");
    // 还没填模型、接口返回的又不多：直接全部填上，用户删掉不要的即可
    if (r.ok && list.length <= 30) {
      setModels((ms) => (ms.some((m) => m.name.trim()) ? ms
        : list.map((m) => ({ name: m.name, ctx: String(m.context || 128000), vis: !!m.vision }))));
    }
  }), []);
  const runProbe = async () => {
    setProbe({ busy: true, error: "", list: null });
    try {
      pending.current = String(await rpc("probeCustomProvider", JSON.stringify({ base_url: f.url, api_key: f.key, anthropic: f.anthropic })) || "");
    } catch (e) {
      setProbe({ busy: false, error: String(e), list: null });
    }
  };
  const have = new Set(models.map((m) => m.name.trim()).filter(Boolean));
  const toggleFetched = (m: CModel) => setModels((ms) => {
    if (ms.some((x) => x.name.trim() === m.name)) {
      const rest = ms.filter((x) => x.name.trim() !== m.name);
      return rest.length ? rest : [{ name: "", ctx: "128000", vis: false }];
    }
    const row = { name: m.name, ctx: String(m.context || 128000), vis: !!m.vision };
    const kept = ms.filter((x) => x.name.trim());
    return [...kept, row];
  });
  const pql = pq.trim().toLowerCase();
  const fetched = (probe.list || []).filter((m) => !pql || m.name.toLowerCase().includes(pql));
  return (
    <div className="st-editor">
      <div className="st-editor-head">
        <button className="kit-link" onClick={onDone}>← {t(lang, "返回供应商列表", "Back to providers")}</button>
        <h3>{isNew ? t(lang, "添加模型供应商", "Add a provider") : f.name || init.name}</h3>
        <p className="st-hint">{t(lang, "配置一个自定义 API 端点和它的模型。", "Configure a custom API endpoint and its models.")}</p>
      </div>
      <div className="dlg-form">
        <div className="dlg-form-2">
          <Field label={t(lang, "名称", "Name")}><TextInput value={f.name} placeholder="Kimi / Qwen / ..." onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label={t(lang, "API 格式", "API format")}>
            <Segmented value={f.anthropic ? "a" : "o"} onChange={(k) => setF({ ...f, anthropic: k === "a" })}
              options={[{ key: "o", label: "OpenAI" }, { key: "a", label: "Anthropic" }]} />
          </Field>
        </div>
        <Field label="Base URL"><TextInput mono value={f.url} placeholder="https://api.example.com/v1" onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
        <Field label="API Key"><TextInput mono type="password" value={f.key} placeholder="sk-..." onChange={(e) => setF({ ...f, key: e.target.value })} /></Field>
        <div className="st-probe">
          <Button size="sm" variant="secondary" disabled={probe.busy || !f.url.trim()} onClick={runProbe}>
            {probe.busy ? <Spinner size={12} /> : <Plug size={13} />}{t(lang, "测试连接并获取模型", "Test connection & fetch models")}
          </Button>
          {probe.error && <span className="st-probe-err">{probe.error}</span>}
          {probe.list && <span className="st-hint is-inline">{t(lang, `连接成功，接口有 ${probe.list.length} 个对话模型`, `Connected: ${probe.list.length} chat models`)}</span>}
        </div>
        {probe.list && probe.list.length > 0 && (
          <div className="st-fetched">
            <div className="st-fetched-head">
              <span className="st-hint">{t(lang, "勾选要用的模型，会加到下面的列表", "Check the models to use; they're added to the list below")}</span>
              {probe.list.length > 8 && (
                <label className="st-fetched-search"><Search size={12} />
                  <input value={pq} onChange={(e) => setPq(e.target.value)} placeholder={t(lang, "筛选…", "Filter…")} />
                </label>
              )}
            </div>
            <div className="st-fetched-list">
              {fetched.map((m) => (
                <button key={m.name} className={cx("st-fetched-item", have.has(m.name) && "is-on")} onClick={() => toggleFetched(m)}>
                  <span className="st-fetched-box">{have.has(m.name) && <Check size={11} />}</span>
                  <span className="kit-mono">{m.name}</span>
                </button>
              ))}
              {fetched.length === 0 && <span className="st-hint">{t(lang, "没有匹配的模型", "No matching models")}</span>}
            </div>
          </div>
        )}
        <div className="kit-field">
          <span className="kit-field-label">{t(lang, "模型列表", "Models")}</span>
          <div className="st-models-table">
            <div className="st-mt-head">
              <span>{t(lang, "模型名", "Model")}</span><span>{t(lang, "上下文窗口", "Context")}</span><span>{t(lang, "图片", "Vision")}</span><span />
            </div>
            {models.map((m, i) => (
              <div key={i} className="st-mt-row">
                <TextInput mono value={m.name} placeholder={t(lang, "模型名", "model-name")} onChange={(e) => setM(i, { name: e.target.value })} />
                <TextInput mono value={m.ctx} placeholder="128000" onChange={(e) => setM(i, { ctx: e.target.value })} />
                <Switch checked={m.vis} onChange={(v) => setM(i, { vis: v })} label="vision" />
                <IconButton size="sm" icon={<Trash2 />} label={t(lang, "移除", "Remove")}
                  onClick={() => setModels((ms) => (ms.length > 1 ? ms.filter((_, j) => j !== i) : [{ name: "", ctx: "128000", vis: false }]))} />
              </div>
            ))}
            <button className="st-mt-add" onClick={() => setModels((ms) => [...ms, { name: "", ctx: "128000", vis: false }])}>
              <Plus size={13} />{t(lang, "添加模型", "Add model")}
            </button>
          </div>
        </div>
        {err && <div className="dlg-err">{err}</div>}
      </div>
      <div className="st-editor-foot">
        {!isNew && (
          <Button variant="ghost" className="st-danger-text" onClick={() => {
            rpc("deleteCustomProvider", init.id).catch(() => {});
            onDone();
          }}><Trash2 size={13} />{t(lang, "删除", "Delete")}</Button>
        )}
        <span style={{ flex: 1 }} />
        <Button variant="ghost" onClick={onDone}>{t(lang, "取消", "Cancel")}</Button>
        <Button variant="primary" disabled={busy} onClick={submit}>{busy && <Spinner size={12} />}{t(lang, "保存", "Save")}</Button>
      </div>
    </div>
  );
}

/* ---------------- 订阅 ---------------- */

export function SubscriptionPage() {
  const lang = useLang();
  const provider = useCtl<string>("provider");
  const { data: provItems } = useRpc<MenuItem[]>("providerItems", [], [], { deps: [provider, lang], signals: ["subscriptionChanged"] });
  const cards = [
    { k: "codex", name: t(lang, "ChatGPT 订阅", "ChatGPT subscription"),
      desc: t(lang, "GPT 模型与 Codex 生图。", "GPT models and Codex images.") },
    { k: "claude_sub", name: t(lang, "Claude 订阅", "Claude subscription"),
      desc: t(lang, "Claude 模型。第三方使用可能导致账号受限。", "Claude models. Third-party use may restrict your account.") },
    { k: "antigravity", name: t(lang, "Google 反重力", "Google Antigravity"),
      desc: t(lang, "Antigravity 提供的模型。", "Models served by Antigravity.") },
  ];
  return (
    <>
      <div className="st-sub-cards">
        {cards.map((c) => {
          const it = provItems.find((x) => x.val === c.k);
          const signedOut = !it || (it.label || "").includes(" · ");
          const active = provider === c.k;
          return (
            <div key={c.k} className={cx("st-sub-card", active && "is-active")}>
              <div className="st-sub-top">
                <span className="st-sub-name">{c.name}</span>
                {active && <Badge tone="accent">{t(lang, "当前", "Current")}</Badge>}
                <Badge tone={signedOut ? "muted" : "ok"}>{signedOut ? t(lang, "未登录", "Signed out") : t(lang, "已登录", "Signed in")}</Badge>
              </div>
              <p className="st-sub-desc">{c.desc}</p>
              <div className="st-sub-actions">
                <Button size="sm" variant={signedOut ? "primary" : "secondary"} onClick={() => rpc("openProviderApiKey", c.k)}>
                  {signedOut ? t(lang, "登录", "Sign in") : t(lang, "管理账号", "Manage account")}
                </Button>
                {!active && <Button size="sm" variant="ghost" onClick={() => rpc("selectProviderModel", c.k, "")}>{t(lang, "设为当前", "Use")}</Button>}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}

/* ---------------- 图片生成 ---------------- */

interface Opt { key: string; label: string }

export function ImagesPage() {
  const lang = useLang();
  const cur = useCtl<string>("defaultImageModel");
  const codexOn = useCtl<boolean>("codexLoggedIn");
  const codexRefreshing = useCtl<boolean>("codexImageRefreshing");
  const { data: meshyOpts } = useRpc<Opt[]>("meshyImageModelOptions", [], [], { deps: [lang] });
  const { data: codexOpts } = useRpc<Opt[]>("codexImageModelOptions", [], [], { deps: [lang, codexOn, codexRefreshing] });
  const Opts = ({ opts }: { opts: Opt[] }) => (
    <div className="st-opt-grid">
      {opts.map((o) => (
        <button key={o.key} className={cx("st-opt", cur === o.key && "is-on")} onClick={() => rpc("setDefaultImageModel", o.key)}>
          <span className={cx("st-radio", cur === o.key && "is-on")} />
          <span>{o.label}</span>
        </button>
      ))}
    </div>
  );
  return (
    <>
      <Section title={t(lang, "默认生图模型", "Default image model")}>
        <div className="st-sublabel">Meshy</div>
        <Opts opts={meshyOpts} />
        {codexOn && (
          <>
            <div className="st-sublabel st-sublabel-row">
              <span>{t(lang, "ChatGPT 订阅（Codex）", "ChatGPT subscription (Codex)")}</span>
              <Button size="sm" variant="ghost" disabled={!!codexRefreshing} onClick={() => rpc("refreshCodexImageModels")}>
                {codexRefreshing ? <Spinner size={12} /> : <RefreshCw size={13} />}{codexRefreshing ? t(lang, "同步中…", "Syncing…") : t(lang, "同步模型", "Sync models")}
              </Button>
            </div>
            <Opts opts={codexOpts} />
          </>
        )}
      </Section>
    </>
  );
}
