// 浏览器 mock 模式下，侧栏 / 顶栏 / 输入框 / 首页 / 命令面板用的合成数据（全部虚构）。
// 只在 mockMode 时由 components/sidebar/rpc.ts 动态引入；生产构建里不会被调用。
// 会改状态的 Slot 在这里做最小模拟（发本地 state / signal 事件），方便调交互。
import { emitLocal } from "../bridge";
import { useApp } from "../store";

const now = () => Date.now() / 1000;
const H = 3600;
const D = 86400;

let sessions = [
  { id: "a1", title: "带侵蚀的山地地形", updated: now() - 120, pinned: false, parent_id: "" },
  { id: "b2", title: "Karma 渲染设置", updated: now() - 3 * D, pinned: true, parent_id: "" },
  { id: "c3", title: "松树散布密度调整", updated: now() - 2 * H, pinned: false, parent_id: "" },
  { id: "c4", title: "松树散布密度调整 (fork)", updated: now() - 1.5 * H, pinned: false, parent_id: "c3" },
  { id: "d5", title: "RBD 破碎 + 约束网络", updated: now() - 1.2 * D, pinned: false, parent_id: "" },
  { id: "e6", title: "USD 资产导出到 Solaris", updated: now() - 4 * D, pinned: false, parent_id: "" },
  { id: "f7", title: "Pyro 爆炸缓存优化", updated: now() - 12 * D, pinned: false, parent_id: "" },
  { id: "g8", title: "VEX 曲线等距重采样", updated: now() - 40 * D, pinned: false, parent_id: "" },
];
let active = 0;
// 多会话同时运行：会话 id -> 正在跑；unread = 在后台跑完、还没切回去看
const runs = new Map<string, ReturnType<typeof setTimeout>>();
const unread = new Set<string>();
const MOCK_RUN_MS = 6000;
let queued: { id: string; text: string }[] = [
  { id: "q1", text: "完成后把雪线 mask 导出成 EXR" },
  { id: "q2", text: "再给松树加一点随机旋转和缩放" },
];
let steers: { id: string; text: string }[] = [{ id: "s1", text: "相机再往东南挪一点" }];
const mid = () => Math.random().toString(36).slice(2, 10);

let en = false;   // 英文版宣传视频（demoReset(..., true)）

function rel(ts: number) {
  const d = Math.max(0, now() - ts);
  if (en) {
    if (d < 60) return "just now";
    if (d < H) return `${Math.floor(d / 60)}m ago`;
    if (d < D) return `${Math.floor(d / H)}h ago`;
    if (d < 7 * D) return `${Math.floor(d / D)}d ago`;
    return `${Math.floor(d / (7 * D))}w ago`;
  }
  if (d < 60) return "刚刚";
  if (d < H) return `${Math.floor(d / 60)} 分钟前`;
  if (d < D) return `${Math.floor(d / H)} 小时前`;
  if (d < 7 * D) return `${Math.floor(d / D)} 天前`;
  return `${Math.floor(d / (7 * D))} 周前`;
}

function sessionItems() {
  const byId = new Map(sessions.map((s, i) => [s.id, i]));
  const kids = new Map<string, number[]>();
  const roots: number[] = [];
  sessions.forEach((s, i) => {
    if (s.parent_id && byId.has(s.parent_id)) kids.set(s.parent_id, [...(kids.get(s.parent_id) || []), i]);
    else roots.push(i);
  });
  const order = [...roots.filter((i) => sessions[i].pinned), ...roots.filter((i) => !sessions[i].pinned)];
  const out: any[] = [];
  const emit = (i: number, depth: number) => {
    const s = sessions[i];
    out.push({
      idx: i, id: s.id, title: s.title, active: i === active, time: rel(s.updated), pinned: s.pinned,
      parent_id: s.parent_id, depth, has_children: !!kids.get(s.id), updated: s.updated,
      running: runs.has(s.id), unread: unread.has(s.id),
    });
    (kids.get(s.id) || []).forEach((c) => emit(c, Math.min(depth + 1, 2)));
  };
  order.forEach((i) => emit(i, 0));
  return out;
}

const sig = (name: string, ...args: any[]) => setTimeout(() => emitLocal("signal", { target: "controller", name, args }), 0);
const setCtl = (values: Record<string, any>) => setTimeout(() => emitLocal("state", { target: "controller", values }), 0);
const toast = (t: string) => sig("toast", t);
const ctl = () => useApp.getState().ctl;

/** 前台换了会话：运行状态跟着前台会话走 */
function syncFgRunning() {
  const id = sessions[active]?.id;
  unread.delete(id);
  setCtl({ running: runs.has(id), stopping: false, statusPhase: runs.has(id) ? "generating" : "" });
}
function finishRun(id: string, stopped = false) {
  const h = runs.get(id);
  if (h) clearTimeout(h);
  runs.delete(id);
  const s = sessions.find((x) => x.id === id);
  if (s && sessions[active]?.id !== id) {
    unread.add(id);
    toast(stopped ? `「${s.title}」已结束` : `「${s.title}」已完成`);
  }
  if (s) s.updated = now();
  syncFgRunning();
  sig("sessionsChanged");
}
function startRun() {
  const id = sessions[active].id;
  runs.set(id, setTimeout(() => finishRun(id), MOCK_RUN_MS));
  syncFgRunning();
  sig("sessionsChanged");
}

const EFFORT_LABELS = { auto: "自动", none: "不思考", minimal: "极低", low: "低", medium: "中", high: "高", xhigh: "超高", max: "最高", ultra: "极限" };
const PROVIDERS: Record<string, { label: string; models: string[]; sub?: boolean; ready?: boolean }> = {
  claude_sub: { label: "Claude 订阅", models: ["claude-opus-5-5", "claude-sonnet-5", "claude-haiku-5"], sub: true },
  openrouter: { label: "OpenRouter", models: ["anthropic/claude-opus-5.5", "openai/gpt-6.1-sol", "google/gemini-4-argon"] },
  deepseek: { label: "DeepSeek", models: ["deepseek-chat", "deepseek-reasoner"], ready: false },
  codex: { label: "ChatGPT 订阅", models: ["gpt-5.2-codex", "gpt-5.2"], sub: true },
};

const MESHY = [
  { ty: "TEXT → 3D", cat: "Meshy", t: "文字生成道具", body: "用 Meshy 生成一个{{物体:风化的石头灯笼}}，{{风格:写实}}风格，导入到 /obj。", note: "" },
  { ty: "IMAGE → 3D", cat: "Meshy", t: "参考图转模型", body: "把我附上的参考图转成 3D 模型，面数控制在 {{面数:3万}} 以内。", note: "需要先附一张图" },
  { ty: "CONCEPT", cat: "Meshy", t: "先出概念图再建模", body: "先画 {{数量:3}} 张{{物体:科幻补给箱}}概念图让我挑，再生成模型。", note: "" },
];
const HOU = [
  { ty: "", cat: "建模", t: "程序化楼梯", body: "做一段程序化楼梯，{{台阶:12}} 阶，总高 {{高度:3米}}。", note: "" },
  { ty: "", cat: "布局", t: "地面散布", body: "地面上撒 {{数量:200}} 个 {{对象:石头}}，旋转和大小都打乱。", note: "" },
  { ty: "", cat: "地形", t: "侵蚀山地", body: "做一块 {{尺寸:2km}} 的山地地形，带水力侵蚀。", note: "" },
  { ty: "", cat: "特效", t: "RBD 破碎", body: "把选中的几何体做 RBD 破碎，碎块 {{数量:50}} 个，从 {{高度:2米}} 落下。", note: "" },
  { ty: "", cat: "渲染", t: "Karma 三点布光", body: "给当前资产搭一套 Karma 三点布光并出一张预览。", note: "" },
];
const MESHY_EN = [
  { ty: "TEXT → 3D", cat: "Meshy", t: "Prop from text", body: "Use Meshy to make a {{object:weathered stone lantern}} in a {{style:realistic}} style and import it into /obj.", note: "" },
  { ty: "IMAGE → 3D", cat: "Meshy", t: "Reference image to model", body: "Turn the attached reference image into a 3D model under {{faces:30k}} faces.", note: "Attach an image first" },
  { ty: "CONCEPT", cat: "Meshy", t: "Concepts first, then model", body: "Draw {{count:3}} {{object:sci-fi supply crate}} concepts for me to pick from, then make the model.", note: "" },
];
const HOU_EN = [
  { ty: "", cat: "Modeling", t: "Procedural stairs", body: "Build a procedural staircase, {{steps:12}} steps, {{height:3m}} tall.", note: "" },
  { ty: "", cat: "Layout", t: "Scatter on ground", body: "Scatter {{count:200}} {{object:rocks}} on the ground, randomize rotation and scale.", note: "" },
  { ty: "", cat: "Terrain", t: "Eroded mountains", body: "Make a {{size:2km}} mountain terrain with hydraulic erosion.", note: "" },
  { ty: "", cat: "FX", t: "RBD fracture", body: "Fracture the selected geometry into {{count:50}} RBD pieces and drop them from {{height:2m}}.", note: "" },
  { ty: "", cat: "Render", t: "Karma three-point light", body: "Set up a Karma three-point light rig for this asset and render a preview.", note: "" },
];
const plain = (b: string) => b.replace(/\{\{([^:}]+):?([^}]*)\}\}/g, (_m, n, d) => d || n);

const NODES = ["/obj/terrain", "/obj/terrain/heightfield1", "/obj/terrain/hf_noise1", "/obj/terrain/hf_erode1",
  "/obj/trees/scatter1", "/obj/trees/copytopoints1", "/out/karma1", "/stage/lights"];

const handlers: Record<string, (args: any[]) => any> = {
  sessionItems: () => sessionItems(),
  switchSession: ([i]) => { if (i !== active) { active = i; syncFgRunning(); sig("sessionsChanged"); } },
  togglePinSession: ([i]) => { sessions[i].pinned = !sessions[i].pinned; sig("sessionsChanged"); },
  renameSession: ([i, t]) => { sessions[i].title = t; sig("sessionsChanged"); },
  deleteSession: ([i]) => {
    if (sessions.length <= 1) return;
    if (runs.has(sessions[i].id)) { toast("该会话正在运行，请先停止再删除"); return; }
    sessions.splice(i, 1);
    if (active >= sessions.length) active = sessions.length - 1;
    sig("sessionsChanged");
  },
  forkSession: ([i]) => {
    const src = sessions[i < 0 ? active : i];
    sessions.push({ id: Math.random().toString(16).slice(2, 10), title: src.title + " (fork)", updated: now(), pinned: false, parent_id: src.id });
    active = sessions.length - 1;
    syncFgRunning();
    sig("sessionsChanged");
    toast("已分叉会话");
  },
  newSession: () => {
    sessions.push({ id: mid(), title: "新对话", updated: now(), pinned: false, parent_id: "" });
    active = sessions.length - 1;
    syncFgRunning();
    sig("sessionsChanged");
  },
  navSessionBack: () => toast("（mock）后退"),
  navSessionForward: () => toast("（mock）前进"),
  providerItems: () => Object.entries(PROVIDERS).map(([k, p]) => ({ label: p.label, val: k, checked: k === ctl().provider, ready: p.ready !== false })),
  builtinProviderItems: () => Object.entries(PROVIDERS).map(([k, p]) => ({ key: k, name: p.label, active: k === ctl().provider, models: p.models, ready: p.ready !== false })),
  customProviderItems: () => [{ id: "lan", name: "局域网 vLLM", base_url: "http://10.0.0.8:8000/v1", api_key: "", anthropic: false,
    models: [{ name: "qwen3-coder-480b", context: 262144, vision: false }], active: ctl().provider === "custom:lan", configured: true }],
  modelItems: () => {
    const p = PROVIDERS[ctl().provider] || { models: [ctl().model] };
    const items: any[] = p.models.map((m) => ({ label: m, val: m, checked: m === ctl().model }));
    if ((p as any).sub) items.push({ sep: true }, { label: "账号：artist@example.com", val: "__sub_account__", checked: false });
    return items;
  },
  effortItems: () => ["low", "medium", "high", "xhigh", "max", "ultra"].map((v) => ({
    label: (EFFORT_LABELS as any)[v] + (v === "medium" ? "（默认）" : ""), val: v, checked: v === ctl().reasoningEffort,
  })),
  setProvider: ([v]) => {
    const p = PROVIDERS[v];
    setCtl({ provider: v, providerLabel: p ? p.label : v, model: p ? p.models[0] : ctl().model });
    return true;
  },
  setModel: ([v]) => { setCtl({ model: v }); return true; },
  selectProviderModel: ([pk, m]) => {
    const p = PROVIDERS[pk];
    setCtl({ provider: pk, providerLabel: p ? p.label : pk.replace("custom:", ""), model: m });
  },
  setReasoningEffort: ([v]) => setCtl({ reasoningEffort: v, reasoningEffortLabel: "推理 · " + (EFFORT_LABELS as any)[v] }),
  openContextLimitsFile: () => toast("openContextLimitsFile"),
  updateFailure: () => ({
    reason: "文件被占用：C:\\Program Files\\Houdini Agent\\_internal\\PySide6\\Qt6Core.dll。占用它的程序：UnrealEditor.exe (PID 12840)。安装目录没有改动，关掉这个程序后重试。",
    from_version: "3.1.13", to_version: "3.1.14", app_dir: "C:\\Program Files\\Houdini Agent", writable: false, mode: "installer", skipped: [],
    log_path: "C:\\Users\\demo\\AppData\\Local\\HoudiniAgent\\update_apply.log",
    log: "[2026-12-17 11:46:41] start mode=installer\n[2026-12-17 11:46:53] setup #45624 ended, installed version is 3.1.13",
  }),
  openUpdateLog: () => toast("openUpdateLog"),
  refreshModels: () => {
    setCtl({ modelsRefreshing: true });
    setTimeout(() => setCtl({ modelsRefreshing: false, modelsUpdatedAt: new Date().toTimeString().slice(0, 5) }), 1200);
  },
  setMode: ([m]) => { setCtl({ mode: m }); return true; },
  setConfirmMode: ([on]) => setCtl({ confirmMode: !!on }),
  setAskDeleteSession: ([on]) => setCtl({ askDeleteSession: !!on }),
  setAppTheme: ([v]) => setCtl({ appTheme: v }),
  menuAction: ([a]) => {
    if (a === "lang_zh" || a === "lang_en") setCtl({ lang: a === "lang_zh" ? "zh" : "en" });
    else toast(`（mock）menuAction: ${a}`);
  },
  tokenStats: () => ({
    requests: 14, input: 812000, output: 41000, reasoning: 9000, cache_read: 640000, cache_write: 52000, cache_miss: 120000,
    total: 853000, avg_per_request: 60928, ctx_used: 18200, ctx_limit: 200000, ctx_text: "18.2k / 200.0k", ctx_pct: 0.091,
    ctx_actual: 19650, cache_total: 812000, cache_hit_rate: 0.79, model: ctl().model, has_breakdown: true,
    bd_messages: 7400, bd_system: 3900, bd_systools: 4600, bd_mcp: 600, bd_skills: 900, bd_memory: 800, bd_buffer: 30000, bd_free: 151800,
    bd_systools_n: 48, bd_mcp_n: 3, bd_skills_n: 12, bd_memory_n: 2, until_compact: 151800,
  }),
  houdiniInstanceItems: () => [
    { label: "H21.0 · forest.hip", val: "18811", checked: true },
    { label: "H20.5 · untitled.hip", val: "18812", checked: false },
    { sep: true },
    { label: "刷新实例列表", val: "__refresh__", checked: false },
    { label: "启动另一个 Houdini…", val: "__launch__", checked: false },
  ],
  selectHoudiniInstance: ([v]) => {
    if (v === "__refresh__") toast("（mock）刷新实例");
    else if (v === "__launch__") sig("requestLaunchAnotherHoudini");
    else setCtl({ activeInstanceLabel: v === "18812" ? "H20.5 · untitled.hip" : "H21.0 · forest.hip" });
  },
  overflowItems: () => [
    { label: "设置…", val: "settings" }, { sep: true },
    { label: "Meshy 资产库", val: "library" }, { label: "导出对话", val: "export" }, { label: "Token 分析", val: "tokens" },
    { label: "压缩上下文", val: "optimize" }, { label: "缓存位置", val: "cache" }, { sep: true }, { label: "清空对话", val: "clear" },
  ],
  meshyMenuItems: () => [
    { label: "打开 Meshy 官网", val: "home" }, { label: "我的工作台", val: "workspace" }, { label: "充值 / 定价", val: "pricing" },
    { sep: true }, { label: "API Key 设置", val: "apikey" }, { label: "API 文档", val: "docs" },
  ],
  queuedPrompts: () => [...queued],
  pendingSteers: () => [...steers],
  enqueuePrompt: ([t]) => { queued.push({ id: mid(), text: String(t) }); sig("queueChanged"); },
  removeQueuedPrompt: ([id]) => { queued = queued.filter((m) => m.id !== id); sig("queueChanged"); },
  clearQueuedPrompts: () => { queued = []; sig("queueChanged"); },
  moveQueuedPrompt: ([id, to]) => {
    const i = queued.findIndex((m) => m.id === id);
    if (i < 0) return;
    const [m] = queued.splice(i, 1);
    queued.splice(Number(to), 0, m);
    sig("queueChanged");
  },
  editQueuedPrompt: ([id]) => {
    const m = queued.find((x) => x.id === id);
    queued = queued.filter((x) => x.id !== id);
    sig("queueChanged");
    if (m) sig("prefillComposer", m.text);
  },
  sendQueuedNow: ([id]) => {
    const m = queued.find((x) => x.id === id);
    queued = queued.filter((x) => x.id !== id);
    if (m && ctl().running) steers.push(m);
    sig("queueChanged");
  },
  recallSteer: ([id]) => {
    const m = steers.find((x) => x.id === id);
    steers = steers.filter((x) => x.id !== id);
    sig("queueChanged");
    if (m) sig("prefillComposer", m.text);
  },
  send: ([t]) => {
    const demo = import.meta.env.DEV ? (window as any).__demoSend : null;
    if (demo) return demo(String(t));
    if (ctl().running) { steers.push({ id: mid(), text: String(t) }); sig("queueChanged"); return true; }
    const s = sessions[active];
    if (s.title === "新对话") s.title = String(t).slice(0, 14);
    setCtl({ promptSuggestion: "" });
    startRun();         // 模拟跑 6 秒；期间可以切到别的会话再发
    return true;
  },
  stop: () => {
    const id = sessions[active].id;
    if (!runs.has(id)) return;
    setCtl({ stopping: true });
    setTimeout(() => finishRun(id, true), 800);
  },
  pendingImageUris: () => [],
  slashCommands: () => [
    { cmd: "/clear", args: "", desc: "开始一个空白会话（当前会话保留在列表里）", kind: "builtin", aliases: ["new"] },
    { cmd: "/compact", args: "", desc: "压缩上下文：把目前的对话总结成摘要，释放空间", kind: "builtin", aliases: [] },
    { cmd: "/model", args: "[模型名]", desc: "切换模型（不带参数打开选择列表）", kind: "builtin", aliases: [] },
    { cmd: "/plan", args: "", desc: "切到计划模式：先出计划，确认后再动手", kind: "builtin", aliases: [] },
    { cmd: "/rename", args: "<名字>", desc: "重命名当前会话", kind: "builtin", aliases: [] },
    { cmd: "/tasks", args: "", desc: "打开任务面板（后台任务与历史）", kind: "builtin", aliases: [] },
    { cmd: "/meshy-3d-workflow", args: "[要求]", desc: "Meshy AI 生成 3D 资产", kind: "skill", aliases: [] },
    { cmd: "/pyro", args: "[要求]", desc: "烟火：烟、火、爆炸（Pyro）", kind: "skill", aliases: [] },
    { cmd: "/terrain-heightfield", args: "[要求]", desc: "HeightField 地形", kind: "skill", aliases: [] },
    { cmd: "/vellum", args: "[要求]", desc: "Vellum 布料 / 软体 / 毛发", kind: "skill", aliases: [] },
  ],
  isSlashCommand: ([t]) => /^\/(clear|new|compact|model|plan|rename|tasks|meshy-3d-workflow)/.test(String(t)),
  runSlash: ([c]) => {
    const t = String(c);
    if (t.startsWith("/plan")) return { ok: true, ui: "mode:Plan" };
    if (t.startsWith("/tasks")) return { ok: true, ui: "open_tasks" };
    if (t === "/rename") return { ok: true, keep: "/rename " };
    toast("（mock）" + t);
    return { ok: true };
  },
  dismissSuggestion: () => setCtl({ promptSuggestion: "" }),
  nodePaths: () => NODES,
  starterMeshy: () => JSON.stringify(en ? MESHY_EN : MESHY),
  starterHou: () => JSON.stringify(en ? HOU_EN : HOU),
  insertStarter: ([b]) => sig("prefillComposer", plain(String(b))),
  subscriptionStatus: () => ({ kind: "claude", title: "Claude 订阅", installed: true, accounts: [{ email: "artist@example.com", plan: "Max", file: "x" }] }),
  commandPaletteItems: ([q]) => {
    const all = [
      { kind: "action", val: "new_session", title: "新建会话", sub: "创建空白对话", tag: "Action" },
      { kind: "action", val: "fork_session", title: "分叉当前会话 (Fork)", sub: "复制历史并创建子分支", tag: "Action" },
      { kind: "action", val: "toggle_find", title: "会话内查找 (Ctrl+F)", sub: "检索当前对话全部消息", tag: "Action" },
      { kind: "action", val: "open_panels", title: "打开场景面板", sub: "用控件调当前场景", tag: "Panel" },
      { kind: "action", val: "open_library", title: "打开 Meshy 3D 资产库", sub: "云端 3D 资产一键导入", tag: "Panel" },
      { kind: "action", val: "optimize", title: "智能压缩上下文", sub: "释放 Token 空间", tag: "Action" },
      { kind: "action", val: "toggle_theme", title: "切换深色 / 浅色主题", sub: "noir ↔ day 即时切换", tag: "Theme" },
      { kind: "action", val: "settings", title: "打开全局设置…", sub: "供应商、模型、外观、配置包", tag: "Config" },
      ...sessionItems().map((s) => ({ kind: "session", val: String(s.idx), title: s.title, sub: s.active ? "当前会话" : s.time, tag: "Session" })),
      ...(PROVIDERS[ctl().provider]?.models || []).map((m) => ({ kind: "model", val: m, title: m, sub: ctl().providerLabel, tag: "Model" })),
      ...(q ? NODES.filter((n) => n.includes(String(q).toLowerCase())).map((n) => ({ kind: "node", val: n, title: n, sub: "在 Houdini 中定位选中节点", tag: "Node" })) : []),
    ];
    const s = String(q || "").toLowerCase();
    return (s ? all.filter((i) => (i.title + " " + i.sub + " " + i.tag).toLowerCase().includes(s)) : all).slice(0, 24);
  },
  runPaletteItem: ([k, v]) => {
    if (k === "session") handlers.switchSession([Number(v)]);
    else if (k === "action" && ["toggle_find", "open_panels", "open_watch", "toggle_pin", "toggle_mini"].includes(v)) sig("paletteUiAction", v);
    else toast(`（mock）runPaletteItem ${k}:${v}`);
  },
  keepAll: () => setCtl({ pendingOps: 0 }),
  undoAll: () => setCtl({ pendingOps: 0 }),
  triggerVoiceDictation: () => toast("（mock）Win+H"),
  pasteImage: () => toast("剪贴板中没有图片"),
};

/** 宣传视频演示（dev/demo-player.ts）：清掉排队 / 引导消息，新开一个会话放在最前 */
const EN_TITLES: Record<string, string> = {
  a1: "Mountain terrain with erosion", b2: "Karma render settings", c3: "Pine scatter density",
  c4: "Pine scatter density (fork)", d5: "RBD fracture + constraints", e6: "Export USD assets to Solaris",
};

export function demoReset(title: string, english = false) {
  en = english;
  if (en) sessions.forEach((s) => { if (EN_TITLES[s.id]) s.title = EN_TITLES[s.id]; });
  queued = [];
  steers = [];
  runs.forEach((h) => clearTimeout(h));
  runs.clear();
  unread.clear();
  sessions = sessions.filter((s) => s.id !== "f7" && s.id !== "g8");
  sessions.unshift({ id: "demo", title, updated: now(), pinned: false, parent_id: "" });
  active = 0;
  sig("queueChanged");
  sig("sessionsChanged");
}

export function hasShellMock(method: string) {
  return method in handlers;
}
export function shellMock(method: string, args: unknown[]) {
  return handlers[method](args as any[]);
}
