// 浏览器 mock 模式下设置 / 弹窗 / 侧面板用的合成数据（结构与 Controller Slot 返回值一致）。
// 由 components/dialogs/rpc.ts 在 mockMode 时优先查询；没列出的方法回落到 fixture.mockCall。
import { emitLocal } from "../bridge";
import { useApp } from "../store";

const setProp = (values: Record<string, unknown>) =>
  useApp.getState().apply({ kind: "state", data: { target: "controller", values } });
const signal = (name: string, ...args: unknown[]) => emitLocal("signal", { target: "controller", name, args });
const toast = (s: string) => signal("toast", s);

let rules = [
  { id: "r1", title: "命名规范", content: "节点名用小写加下划线，例如 hf_erode_main。", enabled: true, source: "ui", readonly: false, path: "" },
  { id: "r2", title: "单位制", content: "场景统一使用米制，1 单位 = 1 米。", enabled: false, source: "ui", readonly: false, path: "" },
  { id: "file:studio.md", title: "工作室渲染约定", content: "渲染器默认 Karma XPU；输出 EXR 半精度。", enabled: true, source: "file", readonly: true, path: "C:/Users/demo/.houdini_agent/rules/studio.md" },
];
let customs = [
  { id: "c1", name: "Kimi", base_url: "https://api.example-kimi.test/v1", api_key: "sk-demo", anthropic: false,
    models: [{ name: "kimi-k2", context: 128000, vision: false }, { name: "kimi-k2-vision", context: 128000, vision: true }], active: false, configured: true },
];
let templates = [{ id: "m1", name: "我的破碎参数", body: "把 {{物体:选中的几何体}} 用 Voronoi 破碎成 {{块数:60}} 块，并加 RBD 约束。" }];
let watch = [
  { id: "w1", name: "每 10 分钟检查 Houdini 连接", kind: "houdini_health", interval_min: 10, prompt: "", enabled: true, last_run_text: "3 分钟前", last_status: "正常" },
  { id: "w2", name: "夜间渲染进度提醒", kind: "prompt", interval_min: 60, prompt: "检查 /out/karma1 的渲染进度并汇报", enabled: false, last_run_text: "尚未执行", last_status: "已暂停" },
];
let projects = [
  { id: "p1", name: "Forest Shot010", root_dir: "D:/projects/forest", instructions: "渲染器 Karma XPU，米制单位。", active: true },
  { id: "p2", name: "Desert Canyon", root_dir: "", instructions: "", active: false },
];
let allowed = ["create_nodes_batch", "set_node_parameter"];

const svgThumb = (hue: number, label: string) =>
  "data:image/svg+xml;utf8," + encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='200' height='160'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='hsl(${hue},28%,72%)'/><stop offset='1' stop-color='hsl(${hue + 30},22%,38%)'/></linearGradient></defs><rect width='200' height='160' fill='url(#g)'/><ellipse cx='100' cy='120' rx='54' ry='10' fill='rgba(0,0,0,.18)'/><path d='M70 112 L100 46 L130 112 Z' fill='rgba(255,255,255,.55)'/><text x='12' y='150' font-family='sans-serif' font-size='11' fill='rgba(255,255,255,.8)'>${label}</text></svg>`);

const library = [
  { id: "a1", kind: "text-to-3d", prompt: "低多边形风格的松树，带积雪", thumbnail: svgThumb(140, "pine"), created_label: "今天 10:12", credits: 20, importable: true, cached: true },
  { id: "a2", kind: "image-to-3d", prompt: "中世纪木质宝箱，金属包边，写实 PBR 材质", thumbnail: svgThumb(30, "chest"), created_label: "昨天", credits: 30, importable: true },
  { id: "a3", kind: "retexture", prompt: "风化砂岩岩石，适合沙漠峡谷", thumbnail: svgThumb(20, "rock"), created_label: "11-28", credits: 10, importable: true, importing: true, import_stage: "下载中…" },
  { id: "a4", kind: "remesh", prompt: "科幻货箱", thumbnail: "", created_label: "11-20", credits: 5, importable: false, expired: true },
  { id: "a5", kind: "text-to-3d", prompt: "石砌拱桥", thumbnail: svgThumb(210, "bridge"), created_label: "11-18", credits: 20, importable: true },
];

const VEX = "// 按坡度给松树密度\nfloat slope = volumesample(1, \"slope\", @P);\nf@density = fit(slope, 0, 35, 1, 0);\nif (f@density < 0.05) removepoint(0, @ptnum);";
const PY = "import hou\n\nnode = hou.node('/obj/terrain/hf_erode1')\nfor p in ('erodability', 'iterations'):\n    parm = node.parm(p)\n    print(p, parm.eval() if parm else None)";

export const mockHandlers: Record<string, (...a: any[]) => any> = {
  /* ---- appearance / general setters ---- */
  setAppTheme: (v) => setProp({ appTheme: v }),
  setAccentKey: (v) => setProp({ accentKey: v }),
  setFontFamilyKey: (v) => setProp({ fontFamilyKey: v }),
  setDensityKey: (v) => setProp({ densityKey: v }),
  setFontScale: (v) => setProp({ fontScale: Math.round(Math.max(0.7, Math.min(1.6, Number(v))) * 100) / 100 }),
  setThink: (v) => setProp({ showThinking: !!v }),
  setConfirmMode: (v) => setProp({ confirmMode: !!v }),
  setCookRealtime: (v) => setProp({ cookRealtime: !!v }),
  setMemoryEnabled: (v) => setProp({ memoryEnabled: !!v }),
  setAskDeleteSession: (v) => setProp({ askDeleteSession: !!v }),
  setAutoSilentUpdate: (v) => setProp({ autoSilentUpdate: !!v }),
  setReasoningEffort: (v) => setProp({ reasoningEffort: v }),
  setDefaultImageModel: (v) => setProp({ defaultImageModel: v }),
  menuAction: (a) => {
    if (a === "lang_zh" || a === "lang_en") setProp({ lang: a === "lang_zh" ? "zh" : "en" });
    else if (a === "update") window.setTimeout(() => signal("openUpdateDialog", "发现新版本 2.2.0", "· 侧面板支持拖拽调宽\n· 设置窗口重新设计\n· 修复若干问题"), 600);
    else if (a === "cache") signal("openInfoDialog", "缓存位置", "C:/Users/demo/AppData/Local/HoudiniAgent/cache");
    else toast(`menuAction: ${a}`);
  },
  showToast: (s) => toast(String(s)),
  copyToClipboard: () => toast("已复制"),

  /* ---- providers ---- */
  effortItems: () => ["low", "medium", "high"].map((v) => ({ label: { low: "低", medium: "中（默认）", high: "高" }[v], val: v, checked: useApp.getState().ctl.reasoningEffort === v })),
  providerItems: () => [
    { label: "Duojie", val: "duojie", checked: useApp.getState().ctl.provider === "duojie" },
    { label: "DeepSeek", val: "deepseek", checked: false },
    { label: "ChatGPT 订阅", val: "codex", checked: false },
    { label: "Claude 订阅 · 未登录", val: "claude_sub", checked: false },
    { label: "Google 反重力 · 未登录", val: "antigravity", checked: false },
    { sep: true },
    ...customs.map((c) => ({ label: c.name, val: "custom:" + c.id, checked: false })),
  ],
  builtinProviderItems: () => {
    const p = useApp.getState().ctl.provider;
    return [
      { key: "duojie", name: "Duojie", models: ["claude-opus-5-5", "claude-sonnet-5", "gpt-5.2"] },
      { key: "deepseek", name: "DeepSeek", models: ["deepseek-chat", "deepseek-reasoner"] },
      { key: "codex", name: "ChatGPT 订阅", models: ["gpt-5.2", "gpt-5.2-codex"] },
      { key: "claude_sub", name: "Claude 订阅", models: ["claude-opus-5-5"] },
      { key: "antigravity", name: "Google 反重力", models: ["gemini-3-pro"] },
    ].map((x) => ({ ...x, active: x.key === p }));
  },
  customProviderItems: () => customs.map((c) => ({ ...c, active: useApp.getState().ctl.provider === "custom:" + c.id })),
  saveCustomProvider: (js) => {
    const d = JSON.parse(js);
    if (!d.name) return { ok: false, error: "请填写名称" };
    if (!d.base_url) return { ok: false, error: "请填写有效的 Base URL" };
    if (!d.models?.length) return { ok: false, error: "请至少添加一个模型" };
    const id = d.id || Math.random().toString(16).slice(2, 10);
    const e = { ...d, id, active: false, configured: true };
    customs = customs.some((c) => c.id === id) ? customs.map((c) => (c.id === id ? e : c)) : [...customs, e];
    signal("customProvidersChanged");
    return { ok: true, id };
  },
  deleteCustomProvider: (id) => {
    customs = customs.filter((c) => c.id !== id);
    signal("customProvidersChanged");
  },
  selectProviderModel: (p, m) => setProp({ provider: p, ...(m ? { model: m } : {}) }),
  refreshModels: () => {
    setProp({ modelsRefreshing: true });
    window.setTimeout(() => setProp({ modelsRefreshing: false, modelsUpdatedAt: new Date().toTimeString().slice(0, 5) }), 1200);
  },
  openProviderApiKey: (p) => (["codex", "claude_sub", "antigravity"].includes(p) ? signal("openSubscriptionDialog") : signal("openApiKeyDialog", p)),
  submitApiKey: () => {
    toast("已保存 API Key");
    return true;
  },
  subscriptionStatus: () => ({
    kind: "codex", title: "ChatGPT 订阅", busy: false, message: "", installed: true, version: "6.6.80",
    accounts: [{ email: "artist@example.com", plan: "Plus", file: "codex-1.json" }],
  }),

  /* ---- images / meshy ---- */
  meshyImageModelOptions: () => [
    { key: "nano-banana", label: "Nano Banana（默认 · 快）" }, { key: "nano-banana-2", label: "Nano Banana 2" },
    { key: "nano-banana-pro", label: "Nano Banana Pro（高质量）" }, { key: "gpt-image-2", label: "GPT Image 2" },
  ],
  codexImageModelOptions: () => [{ key: "codex:gpt-image-1", label: "gpt-image-1" }, { key: "codex:gpt-image-1.5", label: "gpt-image-1.5" }],
  meshyAccount: () => ({ connected: true, key: "msy_****8f2a", balance: 1240 }),
  libraryItems: () => library,
  setLibraryOpen: (v) => setProp({ libraryOpen: !!v }),
  toggleLibrary: () => setProp({ libraryOpen: !useApp.getState().ctl.libraryOpen }),

  /* ---- memory / rules / plugins ---- */
  memoryStats: () => ({ global: 3, project: 1, instructions: 1, has_project: true }),
  memoryItems: (kind) => kind === "instructions"
    ? [{ id: "C:/Users/demo/.houdini_agent/HOUDINI_AGENT.md", title: "HOUDINI_AGENT.md", body: "C:/Users/demo/.houdini_agent/HOUDINI_AGENT.md", meta: "用户级 · 412 字符" }]
    : kind === "project"
      ? [{ id: "p/forest.md", title: "forest_scatter", body: "森林场景 — 松树散布用 /obj/terrain/scatter1，密度上限 0.4。", meta: "project · 2026-11-30 18:20" }]
      : [
        { id: "g/units.md", title: "user_units", body: "偏好 — 用户习惯米制单位，节点名小写下划线。", meta: "user · 2026-11-29 09:12" },
        { id: "g/render.md", title: "render_pref", body: "偏好 — 默认 Karma XPU，预览 64 spp。", meta: "feedback · 2026-11-20 14:03" },
        { id: "g/meshy.md", title: "meshy_style", body: "Meshy 生成默认写实 PBR、低于 30k 面。", meta: "user · 2026-11-12 21:40" },
      ],
  rulesItems: () => rules,
  addRule: () => {
    const id = "r" + Date.now();
    rules = [...rules, { id, title: "未命名", content: "", enabled: true, source: "ui", readonly: false, path: "" }];
    signal("managementChanged");
    return { id, ok: true };
  },
  saveRule: (id, title, content, enabled) => {
    rules = rules.map((r) => (r.id === id ? { ...r, title, content, enabled } : r));
    toast("规则已保存");
    signal("managementChanged");
    return true;
  },
  deleteRule: (id) => signal("openConfirmDialog", "删除规则", "确定要删除这条规则吗？", "tok-rule-" + id),
  acceptDialogConfirm: (tok: string) => {
    if (tok.startsWith("tok-rule-")) {
      rules = rules.filter((r) => r.id !== tok.slice(9));
      signal("managementChanged");
    }
  },
  pluginItems: () => [
    { name: "scene_snapshot", version: "1.2.0", author: "studio", description: "每次修改前自动保存场景快照，可一键回滚。", enabled: true, settings: true },
    { name: "slack_notify", version: "0.3.1", author: "community", description: "长任务完成后发通知到 Slack 频道。", enabled: false, settings: true },
  ],
  pluginSettings: () => [
    { key: "keep", label: "保留快照数", type: "int", value: 10 },
    { key: "on_save", label: "保存时也快照", type: "bool", value: true },
  ],
  toolItems: () => [
    { name: "create_nodes_batch", source: "core", enabled: true, description: "批量创建节点并连线。" },
    { name: "set_node_parameter", source: "core", enabled: true, description: "设置节点参数（支持表达式）。" },
    { name: "execute_python", source: "core", enabled: true, description: "在 Houdini 里执行 Python 代码。" },
    { name: "meshy_text_to_3d", source: "meshy", enabled: true, description: "文本生成 3D 模型。" },
    { name: "snapshot_scene", source: "plugin", plugin_name: "scene_snapshot", enabled: false, description: "保存场景快照。" },
  ],
  skillItems: () => [
    { name: "terrain-heightfield", description: "HeightField 地形全流程：噪声、侵蚀、遮罩与散布。", resources: ["references/erode.md"] },
    { name: "karma-setup", description: "Karma XPU 渲染设置与灯光模板。", resources: [] },
  ],
  userSkillDir: () => "D:/houdini_skills",

  /* ---- sessions / projects / templates ---- */
  sessionAllowedTools: () => allowed,
  clearSessionAllowedTools: () => {
    allowed = [];
  },
  projectItems: () => projects,
  saveProject: (id, name, dir, ins) => {
    const pid = id || "p" + Date.now();
    const e = { id: pid, name, root_dir: dir, instructions: ins, active: true };
    projects = projects.some((p) => p.id === pid) ? projects.map((p) => (p.id === pid ? e : { ...p, active: false })) : [...projects.map((p) => ({ ...p, active: false })), e];
    signal("projectsChanged");
  },
  selectProject: (id) => {
    projects = projects.map((p) => ({ ...p, active: p.id === id }));
    signal("projectsChanged");
  },
  deleteProject: (id) => {
    projects = projects.filter((p) => p.id !== id);
    signal("projectsChanged");
  },
  templateLibrary: () => JSON.stringify({
    meshy: [
      { ty: "文生3D", cat: "Meshy", t: "从文字生成道具", body: "用 Meshy 生成一个 {{物体:中世纪宝箱}}，{{风格:写实}}风格，导入场景并放到原点。", note: "", scratch: true },
      { ty: "图生3D", cat: "Meshy", t: "参考图转模型", body: "把我附上的参考图转成 3D 模型，面数控制在 {{面数:30000}} 以内。", note: "需要先附上一张图片", scratch: true },
    ],
    hou: [
      { ty: "地形", cat: "地形", t: "带侵蚀的山地", body: "做一个 {{尺寸:2km}} 的山地地形，加水力和热侵蚀。", note: "" },
      { ty: "散布", cat: "散布", t: "按坡度散布植被", body: "在地形上按坡度散布 {{物体:松树}}，坡度大于 {{角度:35}} 度的地方不放。", note: "" },
      { ty: "渲染", cat: "渲染", t: "Karma 快速预览", body: "建一个 Karma XPU 预览渲染，{{采样:64}} spp。", note: "" },
    ],
    mine: templates.map((x) => ({ id: x.id, t: x.name, body: x.body })),
  }),
  saveTemplate: (js) => {
    const d = JSON.parse(js);
    if (!d.body) return JSON.stringify({ ok: false, error: "请填写模板内容" });
    const id = d.id || Math.random().toString(16).slice(2, 10);
    const e = { id, name: d.name || "未命名模板", body: d.body };
    templates = templates.some((x) => x.id === id) ? templates.map((x) => (x.id === id ? e : x)) : [...templates, e];
    signal("templatesChanged");
    return JSON.stringify({ ok: true, id });
  },
  deleteTemplate: (id) => {
    templates = templates.filter((x) => x.id !== id);
    signal("templatesChanged");
  },
  insertTemplate: (b) => toast("已填入输入框：" + String(b).slice(0, 20) + "…"),

  /* ---- panels ---- */
  artifactItems: () => [
    { id: "art_1_1", title: "按坡度给松树密度", lang: "vex", code: VEX, row: 1 },
    { id: "art_3_2", title: "import hou", lang: "python", code: PY, row: 3 },
  ],
  activeArtifact: () => ({ id: "art_1_1", title: "按坡度给松树密度", lang: "vex", code: VEX }),
  openArtifact: (title, lang, code) => {
    toast("已更新产物：" + title);
    void lang;
    void code;
  },
  inspectorState: () => {
    const c = useApp.getState().ctl;
    return {
      houdiniConnected: true, instanceLabel: c.activeInstanceLabel || "H21.0 · forest.hip", instanceCount: 2, hipName: "forest.hip",
      hipPath: "D:/projects/forest/forest.hip", hipDir: "D:/projects/forest", scenePath: c.scenePath, sceneSelection: c.sceneSelection,
      ctxPct: 0.091, ctxText: c.ctxText, tokenText: c.tokenText, meshyConnected: true, meshyBalance: 1240, rulesCount: 2,
      pluginsCount: 1, skillsCount: 2, connectorCount: 3, running: c.running, statusPhase: c.statusPhase, pendingOps: 3,
      bgRunning: [{ op: "op1", label: "Meshy · 文生3D 松树", stage: "生成贴图", progress: 62 }], bgDone: 4, bgFail: 1,
    };
  },
  houdiniInstanceItems: () => [
    { label: "H21.0 · forest.hip", val: "18811", checked: true },
    { label: "H21.0 · untitled.hip", val: "18812", checked: false },
    { sep: true },
    { label: "刷新实例列表", val: "__refresh__", checked: false },
    { label: "启动另一个 Houdini…", val: "__launch__", checked: false },
  ],
  tokenStats: () => ({
    requests: 14, input: 182400, output: 22100, reasoning: 6400, cache_read: 151000, cache_write: 18200, cache_miss: 13200,
    total: 204500, avg_per_request: 14607, ctx_used: 18200, ctx_limit: 200000, ctx_pct: 0.091, ctx_actual: 17650,
    cache_hit_rate: 0.83, model: "claude-opus-5-5", has_breakdown: true, bd_messages: 7400, bd_system: 3900, bd_tools: 5200,
    bd_skills: 900, bd_memory: 800, bd_buffer: 30000, bd_free: 151800, bd_tools_n: 38, bd_skills_n: 2, bd_memory_n: 4,
    bd_agents_n: 0, until_compact: 151800,
  }),
  watchItems: () => watch,
  addWatchTask: (name, iv, kind, prompt) => {
    watch = [...watch, { id: "w" + Date.now(), name, kind, interval_min: iv, prompt, enabled: true, last_run_text: "尚未执行", last_status: "已启用" }];
    signal("watchTasksChanged");
  },
  toggleWatchTask: (id, en) => {
    watch = watch.map((w) => (w.id === id ? { ...w, enabled: en } : w));
    signal("watchTasksChanged");
  },
  deleteWatchTask: (id) => {
    watch = watch.filter((w) => w.id !== id);
    signal("watchTasksChanged");
  },
};
