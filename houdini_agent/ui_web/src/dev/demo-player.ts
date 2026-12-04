// 官网宣传视频用的脚本化演示（只在 npm run dev 的 mock 模式下、URL 带 ?demo=<名字> 时载入）。
// 用真实的前端组件渲染：按时间线发出与后端相同的 row / state 事件。tools/record_promo.py 用 Playwright 驱动并录屏。
// 对话是虚构的；工具名、调用顺序遵循 core/system_prompt.py 的工作规则。场景用的是 Houdini Agent 搭出来的真实工程 forest_scene_v2.hip：
// 节点名、连线、check_errors 结果取自对它真实调用工具的输出，视口图是切换显示标记后从 Houdini 截下来的。
import { emitLocal } from "../bridge";
import { useApp } from "../store";
import { demoReset } from "./mock-shell";
import type { Row } from "../types";
import chest1 from "./demo-assets/chest_1.jpg?url";
import chest2 from "./demo-assets/chest_2.jpg?url";
import chest3 from "./demo-assets/chest_3.jpg?url";
import chest3d from "./demo-assets/chest_3d.jpg?url";
import vpAll from "./demo-assets/vp_all.jpg?url";
import vpTerrain from "./demo-assets/vp_terrain.jpg?url";

const abs = (u: string) => new URL(u, location.origin).href;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const now = () => Math.floor(Date.now() / 1000);
const setCtl = (values: Record<string, any>) => emitLocal("state", { target: "controller", values });

let rows: Row[] = [];
const cues = new Map<string, () => void>();
/** Playwright 在做完一个界面动作后调用 window.__demoCue(name) 让脚本继续 */
const cue = (name: string) => new Promise<void>((r) => cues.set(name, r));
/** 等用户在输入框里回一句（Playwright 真的打字发送） */
let replyWaiter: ((t: string) => void) | null = null;
const reply = () => new Promise<string>((r) => { replyWaiter = r; });

function put(row: Row) {
  rows[row.index] = row;
  emitLocal("row", { row: JSON.parse(JSON.stringify(row)), count: rows.length });
}

function user(text: string) {
  put({ index: rows.length, type: "user", payload: { text, ts: now() }, blocks: [] } as Row);
}

function ai() {
  const row = { index: rows.length, type: "ai", payload: { ts: now() }, blocks: [] as any[] } as Row & { blocks: any[] };
  put(row);
  const t0 = Date.now();
  return {
    row,
    add(b: any) { row.blocks.push(b); put(row); return b; },
    upd() { put(row); },
    finish(tools: number, tokens: number) {
      row.payload = { ...row.payload, done_ts: now(), duration_s: Math.round((Date.now() - t0) / 100) / 10, tool_calls: tools, turn_tokens: tokens };
      put(row);
    },
  };
}

/** 文字按小块流出来，像模型在输出 */
async function stream(r: ReturnType<typeof ai>, md: string, cps = 90) {
  const b = r.add({ kind: "prose", md: "" });
  for (let i = 0; i < md.length; i += 6) {
    b.md = md.slice(0, i + 6);
    r.upd();
    await sleep((6 / cps) * 1000);
  }
  b.md = md;
  r.upd();
}

/** 一个工具：先显示运行中，再变成完成 */
async function tool(r: ReturnType<typeof ai>, ex: any, name: string, arg: string, ms: number, detail = "ok", state = "ok") {
  const t = { state: "run", name, arg, time: "", detail: "", t0: now() };
  ex.tools.push(t);
  ex.label = `正在运行 ${ex.tools.length} 个工具…`;
  r.upd();
  await sleep(ms);
  Object.assign(t, { state, time: (ms / 1000).toFixed(1) + "s", detail });
  r.upd();
}

async function think(r: ReturnType<typeof ai>, ex: any, text: string, ms: number) {
  setCtl({ statusPhase: "thinking" });
  const t = { state: "think", name: "思考", arg: text, time: "", detail: text };
  ex.tools.push(t);
  r.upd();
  await sleep(ms);
  t.time = (ms / 1000).toFixed(1) + "s";
  setCtl({ statusPhase: "generating" });
  r.upd();
}

function begin() { setCtl({ running: true, statusPhase: "thinking", promptSuggestion: "" }); }
function end() { setCtl({ running: false, statusPhase: "" }); }

/* ---------------- 演示 1：从零搭一个森林场景（forest_scene_v2.hip 就是 Houdini Agent 搭出来的） ---------------- */
// 节点名、阶段内部的连线、check_errors 的数字都取自这个工程的真实结构；对话和时长是压缩过的示意。
const STAGES = [
  { todo: "S1 地形与河网", path: "S1_TERRAIN", hda: "forest::stage_terrain",
    nodes: ["WORLD_EMPTY", "river_network", "terrain_hf", "water_carve", "WORLD_OUT"] },
  { todo: "S2 选址、道路与土地利用", path: "S2_PLAN", hda: "forest::stage_plan",
    nodes: ["settlement_sites", "road_network", "settlement_layout", "human_imprint", "land_use", "WORLD_OUT"] },
  { todo: "S3 群落、水系与着色", path: "S3_ECOLOGY", hda: "forest::stage_ecology",
    nodes: ["biomes", "water_system", "terrain_shade", "WORLD_OUT"] },
  { todo: "S4 电线、建筑、桥与植被", path: "S4_PLACEMENT", hda: "forest::stage_placement",
    nodes: ["power_lines", "streetlights", "settlement_build", "buildings", "bridges", "ecosystem", "MERGE_INSTANCE_LAYERS",
            "COLLIDE_FOOTPRINT", "COLLIDE_RESOLVE", "COLLIDE_APPLY", "COLLIDE_CLEAN", "COLLIDE_PUT", "WORLD_OUT"] },
];

async function build(text: string) {
  user(text);
  begin();
  await sleep(700);
  const r = ai();
  const ex = r.add({ kind: "exec", label: "", tools: [], shells: [] });
  await think(r, ex, "拆成四个阶段串成流水线，每段读上一段的 WORLD 再写回；每段做成 HDA 方便复用，最后按图层拆输出", 1400);
  await tool(r, ex, "run_skill", "terrain-heightfield", 500, "已加载 Skill：地形与高度场");
  const items = [...STAGES.map((st, i) => ({ id: String(i + 1), text: st.todo, status: "pending" })),
    { id: "5", text: "拆成图层输出，检查并截图", status: "pending" }];
  await tool(r, ex, "add_todo", "5 项", 300, "已添加 5 项待办");
  const todo = r.add({ kind: "todo", items });
  for (let i = 0; i < STAGES.length; i++) {
    const st = STAGES[i];
    items[i].status = "in_progress"; r.upd();
    const at = "/obj/forest_scene/" + st.path;
    await tool(r, ex, "create_nodes_batch", `${at} · ${st.nodes.length} 个节点`, 900, "已创建：" + st.nodes.join("、"));
    if (i === 0) await tool(r, ex, "create_node", "/obj/forest_scene/TERRAIN_CACHE · filecache", 400, "已创建 /obj/forest_scene/TERRAIN_CACHE");
    await tool(r, ex, "save_as_hda", `${at} → ${st.hda}`, 600, `已保存为数字资产 ${st.hda}`);
    items[i].status = "done";
    await tool(r, ex, "update_todo", String(i + 1), 200, "已完成：" + st.todo);
  }
  items[4].status = "in_progress"; r.upd();
  await tool(r, ex, "create_nodes_batch", "/obj/forest_scene · WORLD、GET_* ×5、OUT_* ×6、PREVIEW_ALL", 900,
    "已创建 WORLD → GET_TERRAIN / GET_WATER / GET_WATERFALLS / GET_BRIDGES / GET_POWER_WIRES → OUT_* → PREVIEW_ALL");
  await tool(r, ex, "set_display_flag", "/obj/forest_scene/PREVIEW_ALL", 400, "显示标记：PREVIEW_ALL");
  await tool(r, ex, "check_errors", "/obj/forest_scene", 1300, "检查了 1244 个节点：0 个错误，12 个警告（merge 输入属性不一致）");
  await tool(r, ex, "verify_and_summarize", "/obj/forest_scene", 900, "6 个输出图层都有几何体，流水线连接完整");
  await tool(r, ex, "layout_nodes", "/obj/forest_scene", 300, "已整理 30 个节点的布局");
  await tool(r, ex, "capture_viewport", "Persp · 1600×1055", 1400, "已截图");
  items[4].status = "done";
  ex.label = `已运行 ${ex.tools.length - 1} 个工具`;
  r.upd();
  void todo;
  r.add({ kind: "nodeop", opId: "b1", badge: "+30", text: "创建了 30 个节点和 4 个数字资产", paths: "/obj/forest_scene" });
  await sleep(400);
  r.add({ kind: "image", src: abs(vpAll) });
  await sleep(900);
  await stream(r, [
    "场景搭好了，`/obj/forest_scene` 是一条四段流水线：", "",
    "| 阶段 | 做什么 |", "|---|---|",
    "| `S1_TERRAIN` | river_network → terrain_hf → water_carve，结果缓存到 `TERRAIN_CACHE` |",
    "| `S2_PLAN` | 选址 → 道路 → 村落布局 → 人为痕迹 → 土地利用 |",
    "| `S3_ECOLOGY` | 生物群落 → 水系（湖面、瀑布）→ 地表着色 |",
    "| `S4_PLACEMENT` | 电线 → 路灯 → 村落 → 建筑 → 桥 → 植被，最后统一碰撞避让 |", "",
    "`WORLD` 之后按图层拆成 `OUT_TERRAIN`、`OUT_WATER`、`OUT_WATERFALLS`、`OUT_BRIDGES`、`OUT_POWER_WIRES`、`OUT_INSTANCES`，显示标记在合并它们的 `PREVIEW_ALL` 上。",
    "想单独看哪一层，把显示标记切到对应的 `OUT_*` 就行。",
  ].join("\n"));
  r.finish(ex.tools.length - 1, 48200);
  setCtl({ pendingOps: 1 });
  end();
}

/* ---------------- 演示 2：概念图 → Meshy 3D ---------------- */
async function meshy(text: string) {
  user(text);
  begin();
  await sleep(700);
  const r = ai();
  const ex = r.add({ kind: "exec", label: "", tools: [], shells: [] });
  await think(r, ex, "先出 3 张概念图让用户挑，选定后再转 3D；Meshy 工具不常驻，先用 tool_search 载入", 1200);
  await tool(r, ex, "run_skill", "meshy-3d-workflow", 500, "已加载 Skill：Meshy 3D 资产");
  await tool(r, ex, "tool_search", "meshy", 500, "已载入：meshy_text_to_image、meshy_image_to_3d、meshy_task_status …");
  ex.label = "已运行 2 个工具";
  r.upd();
  const img = r.add({ kind: "meshy", op: "img1", tool: "meshy_text_to_image", stage: "生成图片", progress: 0, status: "IN_PROGRESS", done: false, ok: true, count: 3, images: [] as any[] });
  for (const [i, src] of [chest1, chest2, chest3].entries()) {
    await sleep(1300);
    img.images.push({ index: i, path: abs(src), prompt: "奇幻宝箱 " + (i + 1) });
    r.upd();
  }
  Object.assign(img, { done: true, status: "SUCCEEDED", summary: "已生成 3 张概念图" });
  r.upd();
  await stream(r, "三张概念图在上面。你想用哪一张做 3D？", 70);
  r.finish(2, 5200);
  end();
  user(await reply());
  begin();
  await sleep(600);
  const r2 = ai();
  const m = r2.add({ kind: "meshy", op: "op-3d", tool: "meshy_image_to_3d", stage: "排队中", progress: 0, status: "PENDING", done: false, ok: true, backgroundable: true, thumb: "" });
  for (const [p, st] of [[8, "生成网格"], [27, "生成网格"], [46, "生成网格"], [63, "纹理烘焙"], [81, "纹理烘焙"], [94, "下载模型"]] as [number, string][]) {
    await sleep(800);
    Object.assign(m, { progress: p, stage: st, status: "IN_PROGRESS" });
    r2.upd();
  }
  await sleep(700);
  Object.assign(m, { progress: 100, stage: "完成", status: "SUCCEEDED", done: true, thumb: abs(chest3d), summary: "已生成带 PBR 贴图的模型，导入到 /obj/treasure_chest" });
  r2.upd();
  r2.add({ kind: "nodeop", opId: "m1", badge: "+3", text: "创建了 3 个节点", paths: "/obj/treasure_chest · file1 · matnet" });
  await stream(r2, "模型已经导入 `/obj/treasure_chest`，贴图和材质都接好了。也可以在 **Meshy 资产库**里随时再导出 FBX / GLB。", 80);
  r2.finish(3, 4100);
  end();
}

/* ---------------- 演示 3：Plan 模式，先出计划再逐层检查 ---------------- */
async function plan(text: string) {
  user(text);
  setCtl({ running: true, statusPhase: "planning", promptSuggestion: "" });
  await sleep(1800);
  const steps = [
    { id: "s1", label: "列出输出图层", title: "列出输出图层", state: "pending", risk: "low", detail: "读 /obj/forest_scene，找出 WORLD 之后的 OUT_* 节点", tools: ["get_network_structure"], depends_on: [] },
    { id: "s2", label: "逐层切显示标记并截图", title: "逐层切显示标记并截图", state: "pending", risk: "low", detail: "OUT_TERRAIN、OUT_WATER、OUT_WATERFALLS、OUT_BRIDGES、OUT_POWER_WIRES、OUT_INSTANCES", tools: ["set_display_flag", "capture_viewport"], depends_on: ["s1"] },
    { id: "s3", label: "检查 cook 错误", title: "检查 cook 错误", state: "pending", risk: "low", detail: "整个 /obj/forest_scene 跑一遍 check_errors", tools: ["check_errors"], depends_on: ["s1"] },
    { id: "s4", label: "显示标记回到 PREVIEW_ALL", title: "显示标记回到 PREVIEW_ALL", state: "pending", risk: "low", detail: "恢复成完整场景", tools: ["set_display_flag"], depends_on: ["s2", "s3"] },
  ];
  const row = {
    index: rows.length, type: "plan", blocks: [],
    payload: { title: "逐层检查输出图层", overview: "只读检查：切换显示标记、截图、查错，最后把显示标记恢复原样。", complexity: "low",
      estimated_total_operations: 16, status: "draft", badge: "4 步 · 简单", revision: 1, steps, architecture: { nodes: [], connections: [], groups: [] } },
  } as any;
  put(row);
  end();
  await cue("approved");
  row.payload.status = "executing";
  setCtl({ running: true, statusPhase: "generating" });
  for (const s of steps) {
    s.state = "active";
    put(row);
    await sleep(s.id === "s2" ? 2600 : 1300);
    s.state = "done";
    put(row);
  }
  row.payload.status = "done";
  put(row);
  const r = ai();
  r.add({ kind: "image", src: abs(vpTerrain) });
  await sleep(500);
  r.add({ kind: "image", src: abs(vpAll) });
  await sleep(700);
  await stream(r, [
    "6 个输出图层都能单独显示，上面是 `OUT_TERRAIN` 和恢复后的 `PREVIEW_ALL`。", "",
    "`check_errors` 检查了 1244 个节点：**0 个错误，12 个警告**，大多是 merge 的输入属性不一致（比如 `/obj/forest_scene/PREVIEW_ALL`），不影响显示。",
    "显示标记已经回到 `PREVIEW_ALL`。",
  ].join("\n"), 85);
  r.finish(14, 9100);
  end();
}

const DEMOS: Record<string, (t: string) => Promise<void>> = { build, meshy, plan };

const TITLES: Record<string, string> = { build: "河谷森林场景", meshy: "奇幻宝箱资产", plan: "逐层检查输出图层" };

export function installDemo(name: string) {
  if ((window as any).__demoReady) return;   // StrictMode 下 effect 会跑两次
  rows = [];
  demoReset(TITLES[name] || "新对话");
  useApp.setState({ rows: [] });
  setCtl({ running: false, statusPhase: "", promptSuggestion: "", pendingOps: 0, updateState: "", ctxText: "12.4k / 200.0k",
    activeInstanceLabel: "H21.0 · forest_scene_v2.hip" });
  const w = window as any;
  w.__demoSend = (t: string) => {
    if (replyWaiter) { const r = replyWaiter; replyWaiter = null; r(t); return true; }
    w.__demoDone = false;
    // 真实后端是先返回、再异步推 row；同步推会让首页输入框在清空前就被卸载
    setTimeout(() => void (DEMOS[name] || build)(t).then(() => { w.__demoDone = true; }), 60);
    return true;
  };
  const theme = new URLSearchParams(location.search).get("theme");
  if (theme) setCtl({ appTheme: theme });
  w.__demoCue = (n: string) => { cues.get(n)?.(); cues.delete(n); };
  w.__demoReady = true;
}
