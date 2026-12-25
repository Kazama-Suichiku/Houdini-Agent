// 浏览器 mock 模式下设置 / 弹窗 / 侧面板用的合成数据（结构与 Controller Slot 返回值一致）。
// 由 components/dialogs/rpc.ts 在 mockMode 时优先查询；没列出的方法回落到 fixture.mockCall。
import { emitLocal } from "../bridge";
import { useApp } from "../store";
import { pluginHandlers } from "./mock-plugins";
import { forumHandlers } from "./mock-forum";

const setProp = (values: Record<string, unknown>) =>
  useApp.getState().apply({ kind: "state", data: { target: "controller", values } });
const signal = (name: string, ...args: unknown[]) => emitLocal("signal", { target: "controller", name, args });
const toast = (s: string) => signal("toast", s);

let mockOnboarded = true;
let mockApps = [
  { id: "houdini", name: "Houdini", builtin: true, enabled: true, status: "stopped", detail: [] as string[], tools: 58, skills: 38,
    description: "节点网络、SOP / VEX、解算、渲染、HDA，通过 Houdini 里的 Bridge 操作场景。" },
  { id: "unreal", name: "Unreal Engine", builtin: false, enabled: true, status: "stopped", detail: [] as string[], tools: 22, skills: 17,
    description: "让 Agent 操作 Unreal 编辑器：关卡、资产、导入、材质、地形、PCG。" },
];
let mockTelemetry = true;
let customs = [
  { id: "c1", name: "Kimi", base_url: "https://api.example-kimi.test/v1", api_key: "sk-demo", anthropic: false,
    models: [{ name: "kimi-k2", context: 128000, vision: false }, { name: "kimi-k2-vision", context: 128000, vision: true }], active: false, configured: true },
];
let watch = [
  { id: "w1", name: "每 10 分钟检查 Houdini 连接", kind: "houdini_health", interval_min: 10, prompt: "", enabled: true, last_run_text: "3 分钟前", last_status: "正常" },
  { id: "w2", name: "夜间渲染进度提醒", kind: "prompt", interval_min: 60, prompt: "检查 /out/karma1 的渲染进度并汇报", enabled: false, last_run_text: "尚未执行", last_status: "已暂停" },
];
let projects = [
  { id: "p1", name: "Forest Shot010", root_dir: "D:/projects/forest", instructions: "渲染器 Karma XPU，米制单位。", active: true },
  { id: "p2", name: "Desert Canyon", root_dir: "", instructions: "", active: false },
];
let allowed = ["create_nodes_batch", "set_node_parameter"];
const scenePanelValues: Record<string, unknown> = { height: 220, erosion: 0.4, density: 1.2, sunpos: "morning", snow: 1, tint: [0.42, 0.55, 0.3], offset: [0, 0, 0] };
const scenePanelState = () => ({
  hip: "D:/projects/forest/forest.hip", error: "",
  panels: [{ id: "forest", title: "森林地形", description: "山谷的地形、树木和小路。", scope: ["/obj/terrain", "/obj/forest"],
    groups: [
      { title: "地形形状", controls: [
        { id: "height", label: "山的高度", help: "越大山越陡。", node: "/obj/terrain/hf_noise1", parm: "amp", type: "auto", min: 50, max: 600 },
        { id: "erosion", label: "侵蚀程度", node: "/obj/terrain/erode1", parm: "erosionrate", type: "auto", min: 0, max: 1 },
        { id: "snow", label: "山顶积雪", node: "/obj/terrain/snow1", parm: "enable", type: "auto" },
        { id: "offset", label: "地形偏移", node: "/obj/terrain/xform1", parm: "t", type: "auto" }] },
      { title: "植被", controls: [
        { id: "density", label: "树木密度", help: "每 100 平方米的树木数。", node: "/obj/forest/scatter1", parm: "densityscale", type: "auto", min: 0.1, max: 5 },
        { id: "tint", label: "树叶颜色", node: "/obj/forest/leaf_mat", parm: "basecolor", type: "auto" },
        { id: "old", label: "灌木比例", node: "/obj/forest/shrub_old", parm: "ratio", type: "auto" },
        { id: "rebuild", label: "重建森林", node: "/obj/forest/forest1", parm: "rebuild", type: "button" }] },
      { title: "光照", controls: [
        { id: "sunpos", label: "时间", node: "/obj/sun1", parm: "preset", type: "auto" },
        { id: "skyramp", label: "天空渐变", node: "/obj/sky1", parm: "ramp", type: "auto" }] },
      { title: "输出", controls: [
        { id: "falloff", label: "雾气衰减", help: "从近到远的雾气浓度。", node: "/obj/fog1", parm: "falloff", type: "auto" },
        { id: "cache", label: "缓存文件", node: "/obj/forest/cache1", parm: "file", type: "auto" },
        { id: "cam", label: "渲染相机", node: "/out/karma1", parm: "camera", type: "auto" },
        { id: "wind", label: "风力", node: "/obj/forest/wind1", parm: "amp", type: "auto" }] }],
    presets: [{ name: "稀疏", values: { density: 0.4 } }, { name: "茂密", values: { density: 3 } }] }],
  status: {
    height: { ok: true, kind: "float", value: scenePanelValues.height, min: 0, max: 1000 },
    erosion: { ok: true, kind: "float", value: scenePanelValues.erosion, min: 0, max: 1 },
    snow: { ok: true, kind: "toggle", value: scenePanelValues.snow },
    offset: { ok: true, kind: "vector", value: scenePanelValues.offset },
    density: { ok: true, kind: "float", value: scenePanelValues.density, min: 0, max: 10 },
    tint: { ok: true, kind: "color", value: scenePanelValues.tint },
    old: { ok: false, reason: "节点不存在" },
    rebuild: { ok: true, kind: "button" },
    skyramp: { ok: true, kind: "ramp", ramp: { color: true, keys: [0, 0.55, 1], values: [[0.95, 0.62, 0.38], [0.55, 0.72, 0.92], [0.18, 0.32, 0.62]], basis: ["Linear", "Linear", "Linear"] } },
    falloff: { ok: true, kind: "ramp", ramp: { color: false, keys: [0, 0.4, 1], values: [0, 0.7, 1], basis: ["Linear", "Linear", "Linear"] } },
    cache: { ok: true, kind: "file", value: "$HIP/cache/forest.$F4.bgeo.sc" },
    cam: { ok: true, kind: "node", value: "/obj/cam_main" },
    wind: { ok: true, kind: "float", value: 0.35, driven: "expression", driven_note: "sin($T*2)*0.5" },
    sunpos: { ok: true, kind: "menu", value: scenePanelValues.sunpos, items: ["morning", "noon", "sunset"], labels: ["早晨", "正午", "黄昏"] },
  },
});

const uePanelValues: Record<string, unknown> = { trail_rate: 120, trail_color: [0.55, 0.3, 1, 1], glow: 6, sun: 8, sun_rot: [-38, 120, 0], bloom: 0.8, sparks: true };
const uePanelState = () => ({
  app: "unreal", hip: "/Game/Maps/MagicTrailFX", error: "",
  panels: [{ id: "magic_trail", title: "魔法拖尾", description: "拖尾特效、它的材质和场景光。", level: "/Game/Maps/MagicTrailFX",
    groups: [
      { title: "拖尾", controls: [
        { id: "trail_rate", label: "粒子数量", help: "每秒生成的粒子，越多拖尾越密。", node: "/Game/Maps/MagicTrailFX.MagicTrailFX:PersistentLevel.NS_Trail_1", parm: "user.SpawnRate", type: "auto", min: 0, max: 500 },
        { id: "trail_color", label: "拖尾颜色", node: "/Game/Maps/MagicTrailFX.MagicTrailFX:PersistentLevel.NS_Trail_1", parm: "user.TrailColor", type: "auto" },
        { id: "sparks", label: "火花", node: "/Game/FX/MI_Trail", parm: "UseSparks", type: "auto" },
        { id: "glow", label: "发光强度", node: "/Game/FX/MI_Trail", parm: "EmissiveStrength", type: "auto", min: 0, max: 20 }] },
      { title: "光照", controls: [
        { id: "sun", label: "太阳亮度", node: "/Game/Maps/MagicTrailFX.MagicTrailFX:PersistentLevel.DirectionalLight_0", parm: "intensity", type: "auto", min: 0, max: 20 },
        { id: "sun_rot", label: "太阳方向", node: "/Game/Maps/MagicTrailFX.MagicTrailFX:PersistentLevel.DirectionalLight_0", parm: "rotation", type: "auto" },
        { id: "bloom", label: "泛光", node: "/Game/Maps/MagicTrailFX.MagicTrailFX:PersistentLevel.PostProcessVolume_0", parm: "settings.bloom_intensity", type: "auto", min: 0, max: 4 }] }],
    presets: [{ name: "柔和", values: { glow: 3, bloom: 0.4 } }] }],
  status: {
    trail_rate: { ok: true, kind: "float", value: uePanelValues.trail_rate, target_name: "NS_Trail" },
    trail_color: { ok: true, kind: "color", value: uePanelValues.trail_color, target_name: "NS_Trail", size: 4 },
    sparks: { ok: true, kind: "toggle", value: uePanelValues.sparks, target_name: "MI_Trail" },
    glow: { ok: true, kind: "float", value: uePanelValues.glow, target_name: "MI_Trail" },
    sun: { ok: true, kind: "float", value: uePanelValues.sun, target_name: "Sun" },
    sun_rot: { ok: true, kind: "vector", value: uePanelValues.sun_rot, axes: ["Pitch", "Yaw", "Roll"], target_name: "Sun" },
    bloom: { ok: true, kind: "float", value: uePanelValues.bloom, target_name: "PostProcess" },
  },
});
const panelState = (app: string) => JSON.stringify(app === "unreal" ? uePanelState() : { app: "houdini", ...scenePanelState() });

const svgThumb = (hue: number, label: string) =>
  "data:image/svg+xml;utf8," + encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='200' height='160'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='hsl(${hue},28%,72%)'/><stop offset='1' stop-color='hsl(${hue + 30},22%,38%)'/></linearGradient></defs><rect width='200' height='160' fill='url(#g)'/><ellipse cx='100' cy='120' rx='54' ry='10' fill='rgba(0,0,0,.18)'/><path d='M70 112 L100 46 L130 112 Z' fill='rgba(255,255,255,.55)'/><text x='12' y='150' font-family='sans-serif' font-size='11' fill='rgba(255,255,255,.8)'>${label}</text></svg>`);

const _t = Date.now() / 1000;
const library = [
  { id: "01a237b4-eca9-77a9-b30f-279da556e924", kind: "text-to-3d", prompt: "低多边形风格的松树，带积雪", isImage: false, thumbnail: svgThumb(140, "pine"), images: [], created: _t - 3600, expires: _t + 2.9 * 86400, credits: 20, formats: ["glb", "fbx", "obj", "usdz"], local: true, expired: false, job: "" },
  { id: "01a237b2-1b1b-77ab-94a6-93aa1a5bd1a4", kind: "image-to-3d", prompt: "中世纪木质宝箱，金属包边，写实 PBR 材质", isImage: false, thumbnail: svgThumb(30, "chest"), images: [], created: _t - 2.6 * 86400, expires: _t + 0.4 * 86400, credits: 30, formats: ["glb", "fbx", "obj", "usdz"], local: false, expired: false, job: "" },
  { id: "01a22bb6-5146-727c-9b1e-7bc3d8249c07", kind: "retexture", prompt: "风化砂岩岩石，适合沙漠峡谷", isImage: false, thumbnail: svgThumb(20, "rock"), images: [], created: _t - 86400, expires: _t + 2 * 86400, credits: 10, formats: ["glb", "fbx"], local: false, expired: false, job: "下载中…" },
  { id: "93a9e750-c357-532d-96ac-fc14de2659aa", kind: "image-to-3d", prompt: "", isImage: false, thumbnail: svgThumb(260, "crate"), images: [], created: _t - 20 * 86400, expires: _t - 17 * 86400, credits: 5, formats: ["glb"], local: false, expired: true, job: "" },
  { id: "01a23a39-0000-7000-8000-000000000001", kind: "image-to-image", prompt: "石砌拱桥概念图，晨雾", isImage: true, thumbnail: svgThumb(210, "bridge"), images: ["D:/x/image_0.png"], created: _t - 7200, expires: _t + 2.9 * 86400, credits: 3, formats: [], local: true, expired: false, job: "" },
];


const _now = Date.now() / 1000;
let bgHist = [
  { op: "a1f3c9d2e8", label: "文生3D", tool: "meshy_text_to_3d", stage: "完成", ok: true, summary: "模型已生成：pine_tree_v2.glb（PBR，12.4k 面）\n已下载到 D:/projects/forest/meshy/pine_tree_v2.glb", started: _now - 900, ended: _now - 812 },
  { op: "img3", label: "图片生成", tool: "meshy_text_to_image", stage: "完成", ok: true, summary: "生成 4 张参考图", started: _now - 1400, ended: _now - 1371 },
  { op: "batch2", label: "重打材质", tool: "meshy_retexture", stage: "失败", ok: false, summary: "Meshy 返回 402：余额不足（需要 10 credits）", started: _now - 3000, ended: _now - 2995 },
  { op: "b77e01aa90", label: "图生3D", tool: "meshy_image_to_3d", stage: "完成", ok: true, summary: "模型已生成：rock_cluster.glb", started: _now - 86400, ended: _now - 86100 },
];

// 额度接近用满：发布卡会提示空间不够并给出「升级或加购空间」
const mockQuota = { plan: "free", plan_until: 0, unlimited: false,
  storage: { used: 2140000000, limit: 2147483648, extra: 0, timed: [] },
  download: { used: 380000000, limit: 2147483648, credit: 0, resets_at: Math.floor(Date.now() / 1000) + 20 * 86400 } };
const community = { loggedIn: false, user: { id: 3, name: "kazama", avatar: "", github: "", quota: mockQuota } as any, githubWaiting: false };
const communityAcct = () => ({ loggedIn: community.loggedIn, user: community.loggedIn ? community.user : {}, site: "https://houdini-agent.com",
  myPostsUrl: "https://houdini-agent.com/community/login.html", github: true, githubWaiting: community.githubWaiting });
const communityEv = (d: Record<string, unknown>) => {
  signal("communityEvent", JSON.stringify(d));
  signal("communityAccountChanged");
};

/** 宣传视频（dev/demo-player.ts）：左下角显示一个已登录的社区账号（虚构） */
export function demoCommunityLogin(name: string, email: string) {
  community.loggedIn = true;
  community.user = { ...community.user, name, email };
  signal("communityAccountChanged");
}

const ctxOverrides: Record<string, number> = { "codex|gpt-6.1-sol": 1005000 };

export const mockHandlers: Record<string, (...a: any[]) => any> = {
  ...pluginHandlers,
  /* ---- community ---- */
  ...forumHandlers({ loggedIn: () => community.loggedIn, me: () => community.user }),
  communityAccount: () => communityAcct(),
  communityRefresh: () => undefined,
  communityEmailStart: (email: string) => setTimeout(() => communityEv({ kind: "email_sent", ok: true, email }), 500),
  communityEmailVerify: (_e: string, code: string) => setTimeout(() => {
    if (code === "000000") return communityEv({ kind: "login", ok: false, error: "验证码不对，还可以再试 4 次" });
    community.loggedIn = true;
    communityEv({ kind: "login", ok: true, user: community.user });
  }, 500),
  communityGithubLogin: () => { community.githubWaiting = true; signal("communityAccountChanged"); },
  communityGithubCancel: () => { community.githubWaiting = false; signal("communityAccountChanged"); },
  communityRename: (name: string) => setTimeout(() => { community.user = { ...community.user, name }; communityEv({ kind: "renamed", ok: true, user: community.user }); }, 400),
  communityLogout: () => { community.loggedIn = false; communityEv({ kind: "logout", ok: true }); },
  communityOpenMyPosts: () => toast("打开 houdini-agent.com/community/login.html"),
  communityOpenBuy: () => toast("打开 houdini-agent.com/community/buy.html"),
  communityPublish: () => toast("（mock）开始上传"),
  communityCancel: () => toast("（mock）已取消"),
  communityPreviewUrl: (u: string) => String(u || ""),
  communityPreview: (u: string) => toast("在浏览器打开 " + String(u).slice(0, 60)),
  /* ---- appearance / general setters ---- */
  setAppTheme: (v) => setProp({ appTheme: v }),
  setAccentKey: (v) => setProp({ accentKey: v }),
  setFontFamilyKey: (v) => setProp({ fontFamilyKey: v }),
  setDensityKey: (v) => setProp({ densityKey: v }),
  setFontScale: (v) => setProp({ fontScale: Math.round(Math.max(0.7, Math.min(1.6, Number(v))) * 100) / 100 }),
  setConfirmMode: (v) => setProp({ confirmMode: !!v }),
  setCompactAt: (v) => setProp({ compactAt: Number(v) || 0 }),
  setMemoryEnabled: (v) => setProp({ memoryEnabled: !!v }),
  setAskDeleteSession: (v) => setProp({ askDeleteSession: !!v }),
  setAutoSilentUpdate: (v) => setProp({ autoSilentUpdate: !!v }),
  setReasoningEffort: (v) => setProp({ reasoningEffort: v }),
  setDefaultImageModel: (v) => setProp({ defaultImageModel: v }),
  menuAction: (a) => {
    if (a === "lang_zh" || a === "lang_en") setProp({ lang: a === "lang_zh" ? "zh" : "en" });
    else if (a === "cache") signal("openInfoDialog", "缓存位置", "C:/Users/demo/AppData/Local/HoudiniAgent/cache");
    else toast(`menuAction: ${a}`);
  },
  showToast: (s) => toast(String(s)),
  copyToClipboard: () => toast("已复制"),

  /* ---- 图片查看器 ---- */
  imageInfo: (src) => String(src).startsWith("data:")
    ? { name: "附件图片.svg", path: "", bytes: Math.round(String(src).length * 0.75), exists: true }
    : { name: String(src).split("/").pop(), path: String(src).replace(/^file:\/+/, ""), bytes: 482133, exists: true },
  copyImage: () => (toast("已复制图片"), true),
  saveImageAs: () => (toast("已保存到 C:/Users/demo/Pictures/image.png"), "C:/Users/demo/Pictures/image.png"),
  openImageExternal: () => toast("openImageExternal"),
  revealImage: () => toast("revealImage"),
  retryVideoPreview: () => toast("retryVideoPreview"),
  openMediaExternal: () => toast("openMediaExternal"),
  revealMedia: () => toast("revealMedia"),

  /* ---- providers ---- */
  effortItems: () => ["low", "medium", "high"].map((v) => ({ label: { low: "低", medium: "中（默认）", high: "高" }[v], val: v, checked: useApp.getState().ctl.reasoningEffort === v })),
  providerItems: () => [
    { label: "OpenRouter", val: "openrouter", checked: useApp.getState().ctl.provider === "openrouter" },
    { label: "DeepSeek", val: "deepseek", checked: false, ready: false },
    { label: "ChatGPT 订阅", val: "codex", checked: false },
    { label: "Claude 订阅", val: "claude_sub", checked: useApp.getState().ctl.provider === "claude_sub" },
    { label: "Google 反重力 · 未登录", name: "Google 反重力", login: "out", val: "antigravity", checked: false, ready: false },
    { sep: true },
    ...customs.map((c) => ({ label: c.name, val: "custom:" + c.id, checked: false })),
  ],
  contextLimitItems: () => {
    const c = useApp.getState().ctl;
    const row = (g: string, m: string, d: number) => ({ model: m, default: d, override: ctxOverrides[g + "|" + m] || 0 });
    const or = Array.from({ length: 60 }, (_, i) => row("openrouter", `vendor/model-${i + 1}`, 128000));
    return {
      error: "",
      current: { provider: c.provider, model: c.model },
      groups: [
        { key: "codex", name: "ChatGPT 订阅", rows: [row("codex", "gpt-6.3-astra", 272000), row("codex", "gpt-6.1-sol", 272000), row("codex", "gpt-5.5", 272000)] },
        { key: "claude_sub", name: "Claude 订阅", rows: [row("claude_sub", "claude-opus-5-5", 1000000), row("claude_sub", "claude-sonnet-5-5", 1000000)] },
        { key: "openrouter", name: "OpenRouter", rows: [row("openrouter", "anthropic/claude-opus-5.5", 1000000), ...or] },
      ],
    };
  },
  setContextLimit: (g: string, m: string, v: string) => {
    const k = String(v || "").trim().toLowerCase();
    if (!k) { delete ctxOverrides[g + "|" + m]; return { ok: true, override: 0 }; }
    const mm = /^([\d.]+)([km]?)$/.exec(k);
    const n = mm ? Math.round(parseFloat(mm[1]) * ({ "": 1, k: 1e3, m: 1e6 } as any)[mm[2]]) : 0;
    if (n < 8000 || n > 2e7) return { ok: false, error: "填 8k 到 20m 之间的数，比如 1005k、1m 或 1005000" };
    ctxOverrides[g + "|" + m] = n;
    return { ok: true, override: n };
  },
  builtinProviderItems: () => {
    const p = useApp.getState().ctl.provider;
    return [
      { key: "openrouter", name: "OpenRouter", models: ["anthropic/claude-opus-5.5", "openai/gpt-6.1-sol"] },
      { key: "deepseek", name: "DeepSeek", models: ["deepseek-chat", "deepseek-reasoner"], ready: false },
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
  probeCustomProvider: (js) => {
    const d = JSON.parse(js);
    const token = Math.random().toString(16).slice(2, 10);
    const ok = /^https?:\/\//.test(d.base_url || "");
    const models = ["kimi-k3", "kimi-k3-thinking", "moonshot-v2-128k", "moonshot-v2-vision", "qwen4-max", "qwen4-plus", "qwen4-vl-max",
      "glm-5.2", "glm-5.2-air", "deepseek-v4-pro", "deepseek-v4-flash", "minimax-m3", "doubao-2-pro", "doubao-2-lite"]
      .map((name) => ({ name, context: 200000, vision: /vision|vl/.test(name) }));
    window.setTimeout(() => signal("customProviderProbed", JSON.stringify(ok ? { token, ok: true, models } : { token, ok: false, models: [], error: "连不上 " + d.base_url })), 700);
    return token;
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
    { key: "nano-banana", label: "Nano Banana" }, { key: "nano-banana-2", label: "Nano Banana 2" },
    { key: "nano-banana-2-lite", label: "Nano Banana 2 Lite" }, { key: "nano-banana-2-1", label: "Nano Banana 2.1" },
    { key: "nano-banana-pro", label: "Nano Banana Pro（高质量 · 需 Pro 套餐）" }, { key: "gpt-image-2", label: "GPT Image 2" },
    { key: "gpt-image-2-5-flare", label: "GPT Image 2.5 Flare" }, { key: "gpt-image-2-5-sunburst", label: "GPT Image 2.5 Sunburst" },
    { key: "gpt-image-2-6-flare", label: "GPT Image 2.6 Flare（默认 · 快）" }, { key: "gpt-image-2-6-sunburst", label: "GPT Image 2.6 Sunburst" },
  ],
  codexImageModelOptions: () => [{ key: "codex:gpt-image-1", label: "gpt-image-1" }, { key: "codex:gpt-image-1.5", label: "gpt-image-1.5" }],
  meshyAccount: () => ({ connected: true, key: "msy_****8f2a", balance: 1240 }),
  libraryItems: () => library,
  libraryStatus: () => ({ count: library.length, synced_at: _t - 600, last_error: "", syncing: false }),
  refreshLibrary: () => toast("同步中…"),
  importLibraryItem: () => toast("已导入 Houdini"),
  exportLibraryItem: (_id: string, f: string) => toast("已导出 " + (f || "图片")),
  revealLibraryItem: () => toast("打开文件夹"),
  useLibraryItemInChat: () => toast("已放进输入框"),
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
  readMemoryFile: (path) => ({ ok: true, path: String(path), name: String(path).split("/").pop(), text: ["---", "name: user_units", "type: user", "---", "", "用户习惯米制单位，节点名小写下划线。", ""].join("\n") }),
  writeMemoryFile: () => true,
  editInstructions: () => "C:/Users/demo/.houdini_agent/HOUDINI_AGENT.md",
  openMemoryFile: () => {},
  sendFeedback: () => { setTimeout(() => { signal("feedbackResult", true, "反馈已发送，谢谢！"); toast("反馈已发送，谢谢！"); }, 600); },
  telemetryState: () => ({ enabled: mockTelemetry, env_off: false }),
  setTelemetryEnabled: (v) => { mockTelemetry = !!v; toast(v ? "已开启匿名用量统计" : "已关闭匿名用量统计"); signal("managementChanged"); },
  releaseNotes: () => JSON.stringify({ releases: [
    { version: "2.1.8", date: "2026-11-26", added: [], improved: ["版本更新优先下载只含改动部分的小补丁（约 5 MB），不用每次下载完整安装包。"], fixed: ["更新后程序连续两次启动失败时，自动退回到上一个能正常运行的版本。"] },
    { version: "2.1.5", date: "2026-11-26", added: ["后台自动下载更新，重启或下次退出时安装。"], improved: [], fixed: [] },
  ] }),
  acceptDialogConfirm: () => {},
  skillItems: () => [
    { name: "terrain-heightfield", description: "HeightField 地形全流程：噪声、侵蚀、遮罩与散布。", resources: ["references/erode.md"] },
    { name: "karma-setup", description: "Karma XPU 渲染设置与灯光模板。", resources: [] },
    { name: "ue-editor-core", description: "Unreal Editor Python basics for the ue_* tools.", resources: [], source: "plugin:unreal" },
  ],
  appItems: () => mockApps.map((a) => ({ ...a, status: a.enabled ? a.status : "stopped" })),
  appsOnboarded: () => mockOnboarded,
  chooseApps: (ids) => {
    const set = new Set((ids as string[]) || []);
    mockApps = mockApps.map((a) => ({ ...a, enabled: set.has(a.id) }));
    mockOnboarded = true;
    signal("managementChanged");
  },
  appOpenTargets: (id) => (id === "unreal" ? [
    { id: "D:/UE/ShooterDemo/ShooterDemo.uproject", label: "ShooterDemo", detail: "UE 5.7 · 2026-12-06 21:14" },
    { id: "D:/UE/CityBlock/CityBlock.uproject", label: "CityBlock", detail: "UE 5.7 · 2026-12-02 17:07" },
    { id: "", label: "只打开编辑器（工程浏览器）", detail: "" },
  ] : []),
  openApp: (id, target) => toast(id === "houdini" ? "（弹出 Houdini 版本选择）" : "正在用 UE 5.7 打开" + (target ? "工程 " + String(target).split("/").pop() : "编辑器")),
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
  insertStarter: (b) => toast("已填入输入框：" + String(b).slice(0, 20) + "…"),

  /* ---- panels ---- */
  refreshScenePanels: (app: string) => {
    signal("scenePanelsData", panelState(app));
  },
  setScenePanelValues: (app: string, _p: string, json: string) => {
    Object.assign(app === "unreal" ? uePanelValues : scenePanelValues, JSON.parse(json));
    signal("scenePanelsData", panelState(app));
  },
  applyScenePanelPreset: (app: string, _p: string, name: string) => {
    if (app === "unreal") Object.assign(uePanelValues, { glow: 3, bloom: 0.4 });
    else Object.assign(scenePanelValues, name === "茂密" ? { density: 3 } : { density: 0.4 });
    signal("scenePanelsData", panelState(app));
  },
  pressScenePanelButton: () => toast("已重建森林"),
  saveScenePanelPreset: (_a: string, _p: string, name: string) => toast("已存预设：" + name),
  deleteScenePanelPreset: () => toast("已删除预设"),
  removeScenePanelControl: () => toast("已从面板移除"),
  deleteScenePanel: () => toast("已删除面板"),
  bgJobOutput: () => "[cliffs] 读取 forest_scene_v2.hip\n[cliffs] 336 块崖壁\n[cliffs] 写 FBX 120/336…",
  stopBgJob: () => true,
  clearBgHistory: () => { bgHist = []; signal("bgTasksChanged"); },
  inspectorState: () => {
    const c = useApp.getState().ctl;
    return {
      houdiniConnected: true, instanceLabel: c.activeInstanceLabel || "H21.0 · forest.hip", instanceCount: 2, hipName: "forest.hip",
      hipPath: "D:/projects/forest/forest.hip", hipDir: "D:/projects/forest", scenePath: c.scenePath, sceneSelection: c.sceneSelection,
      ctxPct: 0.091, ctxText: c.ctxText, tokenText: c.tokenText, meshyConnected: true, meshyBalance: 1240,
      skillsCount: 2, connectorCount: 3, running: c.running, statusPhase: c.statusPhase, pendingOps: 3,
      bgRunning: [{ op: "op1", label: "Meshy · 文生3D 松树", stage: "生成贴图", progress: 62 }], shellRunning: [{ id: "j1", label: "导出崖壁 FBX", command: "hython D:/Houdini21/scripts/ue_export/ue_cliffs.py --out D:/export/cliffs", started: Date.now() / 1000 - 95 }], bgDone: bgHist.length, bgFail: bgHist.filter((h) => !h.ok).length, bgHistory: bgHist,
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
    cache_hit_rate: 0.83, model: "claude-opus-5-5", has_breakdown: true, bd_messages: 7400, bd_system: 3900, bd_systools: 4600, bd_mcp: 600, bd_plugin: 1200,
    bd_skills: 900, bd_memory: 800, bd_buffer: 30000, bd_free: 151800, bd_systools_n: 38, bd_mcp_n: 3, bd_plugin_n: 2, bd_plugin_avail: 20, bd_skills_n: 40, bd_memory_n: 4, until_compact: 151800,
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
