// 浏览器开发模式（npm run dev）用的假数据。内容是合成的，结构与 Controller 输出一致。
import type { Snapshot } from "../types";

const ctl: Record<string, any> = {
  mode: "Agent",
  provider: "claude_sub", providerLabel: "Claude 订阅", model: "claude-opus-5-5",
  reasoningEffort: "medium", reasoningEffortLabel: "推理 · 中", running: false, confirmMode: false, compactAt: 0,
  askDeleteSession: true, canGoBack: false, canGoForward: false, autoSilentUpdate: true,
  appVersion: "3.1.11", memoryEnabled: true, imageCount: 0, fontScale: 1, appTheme: "graphite",
  accentKey: "clay", fontFamilyKey: "editorial", densityKey: "standard", defaultImageModel: "gpt-image-2-6-flare",
  codexLoggedIn: false, codexImageRefreshing: false, lang: "zh", ctxText: "18.2k / 200.0k",
  tokenText: "41.3k tokens", statusPhase: "", promptSuggestion: "截图看看效果", promptSuggestionEnabled: true, pendingOps: 0, updateState: "staged", updateVersion: "2.2.0", updateDetail: "", updateProgress: 100,
  libraryOpen: false, libraryLoading: false, modelsRefreshing: false,
  modelsUpdatedAt: "10:02", scenePath: "/obj/terrain", sceneSelection: "heightfield_noise1",
  activeInstanceLabel: "H21.0 · forest.hip", houdiniInstanceCount: 1, houdiniConnected: true, stopping: false,
  connectedApps: [{ id: "houdini", name: "Houdini", label: "H21.0 · forest.hip" }, { id: "unreal", name: "Unreal Engine", label: "UE 5.7 · Forest" }],
};

const rows = [
  { index: 0, type: "user", payload: { text: "做一个带侵蚀的山地地形，再撒一些松树", ts: 1764640000 }, blocks: [] },
  {
    index: 1, type: "ai", payload: { hip: "D:/Projects/terrain/mountain_v2.hip", ts: 1764640005, duration_s: 41.2, tool_calls: 6, turn_tokens: 12800 },
    blocks: [
      { kind: "thinking", dur: "2.1s", text: "先看 /obj 下有没有现成网络，然后用 HeightField 全流程。" },
      {
        kind: "exec", label: "Completed · 4 tools",
        tools: [
          { state: "ok", name: "get_network_structure", arg: "/obj", time: "0.2s", detail: "## /obj\n（空网络）" },
          { state: "ok", name: "run_skill", arg: "terrain-heightfield", time: "0.1s", detail: "已加载 skill 正文 4.2k 字" },
          { state: "ok", name: "create_nodes_batch", arg: "heightfield → noise → erode", time: "1.4s", detail: "创建 5 个节点" },
          { state: "warn", name: "set_node_parameter", arg: "erode1 / iterations", time: "0.3s", detail: "参数名不存在：iterations（应为 erodability）" },
        ],
        shells: [
          { shellKind: "execute_python", code: "n = hou.node('/obj/terrain/erode1')\nprint(n.parm('erodability').eval())", output: "输出:\n0.35\n执行时间: 0.004s", error: "", success: true },
        ],
      },
      { kind: "nodeop", badge: "+5", text: "创建了 5 个节点", paths: ["/obj/terrain/heightfield1", "/obj/terrain/hf_noise1", "/obj/terrain/hf_erode1"] },
      { kind: "prose", md: "地形已经搭好：\n\n| 节点 | 作用 |\n|---|---|\n| `heightfield1` | 2km × 2km 底板 |\n| `hf_noise1` | 山体噪声 |\n| `hf_erode1` | 水力 + 热侵蚀 |\n\n侵蚀强度用 $k = 0.35$，可以在 `/obj/terrain/hf_erode1` 上调。" },
      { kind: "code", lang: "vex", code: "// 按坡度给松树密度\nfloat slope = volumesample(1, \"slope\", @P);\nf@density = fit(slope, 0, 35, 1, 0);" },
    ],
  },
  { index: 2, type: "user", payload: { text: "松树太密了，减一半", ts: 1764640100 }, blocks: [] },
  {
    index: 3, type: "ai", payload: { ts: 1764640105 },
    blocks: [
      { kind: "todo", items: [
        { id: "1", text: "调低散布密度", status: "done" },
        { id: "2", text: "重新 cook 并截图确认", status: "pending" },
      ] },
      { kind: "prose", md: "密度已经从 0.8 降到 0.4，接下来截图确认效果。" },
    ],
  },
];

export function mockSnapshot(): Snapshot {
  return {
    controller: { ...ctl },
    window: { frameless: true, maximized: false, pinnedOnTop: false, miniMode: false },
    methods: { controller: [], window: [] },
    rows: rows as any,
  };
}

export function mockCall(target: string, method: string, args: unknown[]): any {
  console.info("[mock call]", target, method, args);
  if (method === "sessionItems") {
    return [
      { idx: 0, id: "a1", title: "带侵蚀的山地地形", active: true, time: "2 分钟前", pinned: false, parent_id: "", depth: 0, has_children: false },
      { idx: 1, id: "b2", title: "Karma 渲染设置", active: false, time: "昨天", pinned: true, parent_id: "", depth: 0, has_children: false },
    ];
  }
  return null;
}
