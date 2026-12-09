// 官网宣传视频用的脚本化演示（只在 npm run dev 的 mock 模式下、URL 带 ?demo=<名字> 时载入）。
// 用真实的前端组件渲染：按时间线发出与后端相同的 row / state 事件。tools/record_promo.py 用 Playwright 驱动并录屏。
// 对话是虚构的；工具名、调用顺序遵循 core/system_prompt.py 的工作规则。场景用的是 Houdini Agent 搭出来的真实工程 forest_scene_v2.hip：
// 节点名、连线、check_errors 结果取自对它真实调用工具的输出，视口图是切换显示标记后从 Houdini 截下来的。
import { emitLocal } from "../bridge";
import { useApp } from "../store";
import { demoReset } from "./mock-shell";
import { demoCommunityLogin } from "./mock-panels";
import type { Row } from "../types";
import chest1 from "./demo-assets/chest_1.jpg?url";
import chest2 from "./demo-assets/chest_2.jpg?url";
import chest3 from "./demo-assets/chest_3.jpg?url";
import chest3d from "./demo-assets/chest_3d.jpg?url";
import vpAll from "./demo-assets/vp_all.jpg?url";
import vpTerrain from "./demo-assets/vp_terrain.jpg?url";
import mtConcept1 from "./demo-assets/mt_concept1.jpg?url";
import mtConcept2 from "./demo-assets/mt_concept2.jpg?url";
import mtR1 from "./demo-assets/mt_r1.jpg?url";
import mtR3 from "./demo-assets/mt_r3.jpg?url";
import mtPuff from "./demo-assets/mt_puff.jpg?url";
import mtR5 from "./demo-assets/mt_r5.jpg?url";
import mtR7 from "./demo-assets/mt_r7.jpg?url";
import mtR9 from "./demo-assets/mt_r9.jpg?url";

/** ?lang=en 录英文版：界面语言、对话内容、会话标题都换成英文 */
const EN = new URLSearchParams(location.search).get("lang") === "en";
const L = (zh: string, en: string) => (EN ? en : zh);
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
  ex.label = L(`正在运行 ${ex.tools.length} 个工具…`, `Running ${ex.tools.length} tools…`);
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
  { todo: L("S1 地形与河网", "S1 Terrain and rivers"), path: "S1_TERRAIN", hda: "forest::stage_terrain",
    nodes: ["WORLD_EMPTY", "river_network", "terrain_hf", "water_carve", "WORLD_OUT"] },
  { todo: L("S2 选址、道路与土地利用", "S2 Sites, roads and land use"), path: "S2_PLAN", hda: "forest::stage_plan",
    nodes: ["settlement_sites", "road_network", "settlement_layout", "human_imprint", "land_use", "WORLD_OUT"] },
  { todo: L("S3 群落、水系与着色", "S3 Biomes, water and shading"), path: "S3_ECOLOGY", hda: "forest::stage_ecology",
    nodes: ["biomes", "water_system", "terrain_shade", "WORLD_OUT"] },
  { todo: L("S4 电线、建筑、桥与植被", "S4 Power lines, buildings, bridges and trees"), path: "S4_PLACEMENT", hda: "forest::stage_placement",
    nodes: ["power_lines", "streetlights", "settlement_build", "buildings", "bridges", "ecosystem", "MERGE_INSTANCE_LAYERS",
            "COLLIDE_FOOTPRINT", "COLLIDE_RESOLVE", "COLLIDE_APPLY", "COLLIDE_CLEAN", "COLLIDE_PUT", "WORLD_OUT"] },
];

async function build(text: string) {
  user(text);
  begin();
  await sleep(700);
  const r = ai();
  const ex = r.add({ kind: "exec", label: "", tools: [], shells: [] });
  await think(r, ex, L("拆成四个阶段串成流水线，每段读上一段的 WORLD 再写回；每段做成 HDA 方便复用，最后按图层拆输出", "Split it into four stages in one pipeline, each reading the previous WORLD and writing it back; make every stage an HDA so it can be reused, then split the output by layer"), 1400);
  await tool(r, ex, "run_skill", "terrain-heightfield", 500, L("已加载 Skill：地形与高度场", "Loaded skill: Terrain and heightfields"));
  const items = [...STAGES.map((st, i) => ({ id: String(i + 1), text: st.todo, status: "pending" })),
    { id: "5", text: L("拆成图层输出，检查并截图", "Split outputs by layer, check and capture"), status: "pending" }];
  await tool(r, ex, "add_todo", L("5 项", "5 items"), 300, L("已添加 5 项待办", "Added 5 to-dos"));
  const todo = r.add({ kind: "todo", items });
  for (let i = 0; i < STAGES.length; i++) {
    const st = STAGES[i];
    items[i].status = "in_progress"; r.upd();
    const at = "/obj/forest_scene/" + st.path;
    await tool(r, ex, "create_nodes_batch", L(`${at} · ${st.nodes.length} 个节点`, `${at} · ${st.nodes.length} nodes`), 900, L("已创建：", "Created: ") + st.nodes.join(L("、", ", ")));
    if (i === 0) await tool(r, ex, "create_node", "/obj/forest_scene/TERRAIN_CACHE · filecache", 400, L("已创建 ", "Created ") + "/obj/forest_scene/TERRAIN_CACHE");
    await tool(r, ex, "save_as_hda", `${at} → ${st.hda}`, 600, L(`已保存为数字资产 ${st.hda}`, `Saved as digital asset ${st.hda}`));
    items[i].status = "done";
    await tool(r, ex, "update_todo", String(i + 1), 200, L("已完成：", "Done: ") + st.todo);
  }
  items[4].status = "in_progress"; r.upd();
  await tool(r, ex, "create_nodes_batch", "/obj/forest_scene · WORLD、GET_* ×5、OUT_* ×6、PREVIEW_ALL", 900,
    L("已创建 ", "Created ") + "WORLD → GET_TERRAIN / GET_WATER / GET_WATERFALLS / GET_BRIDGES / GET_POWER_WIRES → OUT_* → PREVIEW_ALL");
  await tool(r, ex, "set_display_flag", "/obj/forest_scene/PREVIEW_ALL", 400, L("显示标记：", "Display flag: ") + "PREVIEW_ALL");
  await tool(r, ex, "check_errors", "/obj/forest_scene", 1300, L("检查了 1244 个节点：0 个错误，12 个警告（merge 输入属性不一致）", "Checked 1244 nodes: 0 errors, 12 warnings (mismatched merge input attributes)"));
  await tool(r, ex, "verify_and_summarize", "/obj/forest_scene", 900, L("6 个输出图层都有几何体，流水线连接完整", "All 6 output layers have geometry and the pipeline is fully connected"));
  await tool(r, ex, "layout_nodes", "/obj/forest_scene", 300, L("已整理 30 个节点的布局", "Laid out 30 nodes"));
  await tool(r, ex, "capture_viewport", "Persp · 1600×1055", 1400, L("已截图", "Captured"));
  items[4].status = "done";
  ex.label = L(`已运行 ${ex.tools.length - 1} 个工具`, `Ran ${ex.tools.length - 1} tools`);
  r.upd();
  void todo;
  r.add({ kind: "nodeop", opId: "b1", badge: "+30", text: L("创建了 30 个节点和 4 个数字资产", "Created 30 nodes and 4 digital assets"), paths: "/obj/forest_scene" });
  await sleep(400);
  r.add({ kind: "image", src: abs(vpAll) });
  await sleep(900);
  await stream(r, (EN ? [
    "The scene is ready. `/obj/forest_scene` is a four-stage pipeline:", "",
    "| Stage | What it does |", "|---|---|",
    "| `S1_TERRAIN` | river_network → terrain_hf → water_carve, cached to `TERRAIN_CACHE` |",
    "| `S2_PLAN` | sites → roads → village layout → human imprint → land use |",
    "| `S3_ECOLOGY` | biomes → water (lake, waterfalls) → terrain shading |",
    "| `S4_PLACEMENT` | power lines → streetlights → village → buildings → bridges → trees, then one collision pass |", "",
    "After `WORLD` the output is split into `OUT_TERRAIN`, `OUT_WATER`, `OUT_WATERFALLS`, `OUT_BRIDGES`, `OUT_POWER_WIRES` and `OUT_INSTANCES`; the display flag is on `PREVIEW_ALL`, which merges them.",
    "To look at one layer on its own, move the display flag to that `OUT_*` node.",
  ] : [
    "场景搭好了，`/obj/forest_scene` 是一条四段流水线：", "",
    "| 阶段 | 做什么 |", "|---|---|",
    "| `S1_TERRAIN` | river_network → terrain_hf → water_carve，结果缓存到 `TERRAIN_CACHE` |",
    "| `S2_PLAN` | 选址 → 道路 → 村落布局 → 人为痕迹 → 土地利用 |",
    "| `S3_ECOLOGY` | 生物群落 → 水系（湖面、瀑布）→ 地表着色 |",
    "| `S4_PLACEMENT` | 电线 → 路灯 → 村落 → 建筑 → 桥 → 植被，最后统一碰撞避让 |", "",
    "`WORLD` 之后按图层拆成 `OUT_TERRAIN`、`OUT_WATER`、`OUT_WATERFALLS`、`OUT_BRIDGES`、`OUT_POWER_WIRES`、`OUT_INSTANCES`，显示标记在合并它们的 `PREVIEW_ALL` 上。",
    "想单独看哪一层，把显示标记切到对应的 `OUT_*` 就行。",
  ]).join("\n"));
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
  await think(r, ex, L("先出 3 张概念图让用户挑，选定后再转 3D；Meshy 工具不常驻，先用 tool_search 载入", "Make 3 concepts for the user to pick from, then turn the chosen one into 3D; Meshy tools are deferred, so load them with tool_search first"), 1200);
  await tool(r, ex, "run_skill", "meshy-3d-workflow", 500, L("已加载 Skill：Meshy 3D 资产", "Loaded skill: Meshy 3D assets"));
  await tool(r, ex, "tool_search", "meshy", 500, L("已载入：", "Loaded: ") + "meshy_text_to_image、meshy_image_to_3d、meshy_task_status …");
  ex.label = L("已运行 2 个工具", "Ran 2 tools");
  r.upd();
  const img = r.add({ kind: "meshy", op: "img1", tool: "meshy_text_to_image", stage: L("生成图片", "Generating images"), progress: 0, status: "IN_PROGRESS", done: false, ok: true, count: 3, images: [] as any[] });
  for (const [i, src] of [chest1, chest2, chest3].entries()) {
    await sleep(1300);
    img.images.push({ index: i, path: abs(src), prompt: L("奇幻宝箱 ", "Fantasy chest ") + (i + 1) });
    r.upd();
  }
  Object.assign(img, { done: true, status: "SUCCEEDED", summary: L("已生成 3 张概念图", "Generated 3 concepts") });
  r.upd();
  await stream(r, L("三张概念图在上面。你想用哪一张做 3D？", "Here are three concepts. Which one should I turn into 3D?"), 70);
  r.finish(2, 5200);
  end();
  user(await reply());
  begin();
  await sleep(600);
  const r2 = ai();
  const m = r2.add({ kind: "meshy", op: "op-3d", tool: "meshy_image_to_3d", stage: L("排队中", "Queued"), progress: 0, status: "PENDING", done: false, ok: true, backgroundable: true, thumb: "" });
  for (const [p, st] of [[8, L("生成网格", "Generating mesh")], [27, L("生成网格", "Generating mesh")], [46, L("生成网格", "Generating mesh")], [63, L("纹理烘焙", "Baking textures")], [81, L("纹理烘焙", "Baking textures")], [94, L("下载模型", "Downloading model")]] as [number, string][]) {
    await sleep(800);
    Object.assign(m, { progress: p, stage: st, status: "IN_PROGRESS" });
    r2.upd();
  }
  await sleep(700);
  Object.assign(m, { progress: 100, stage: L("完成", "Done"), status: "SUCCEEDED", done: true, thumb: abs(chest3d), summary: L("已生成带 PBR 贴图的模型，导入到 /obj/treasure_chest", "Generated a model with PBR textures and imported it to /obj/treasure_chest") });
  r2.upd();
  r2.add({ kind: "nodeop", opId: "m1", badge: "+3", text: L("创建了 3 个节点", "Created 3 nodes"), paths: "/obj/treasure_chest · file1 · matnet" });
  await stream(r2, L("模型已经导入 `/obj/treasure_chest`，贴图和材质都接好了。也可以在 **Meshy 资产库**里随时再导出 FBX / GLB。", "The model is in `/obj/treasure_chest` with its textures and material hooked up. You can export it as FBX / GLB from the **Meshy library** any time."), 80);
  r2.finish(3, 4100);
  end();
}

/* ---------------- 演示 3：Plan 模式，先出计划再逐层检查 ---------------- */
async function plan(text: string) {
  user(text);
  setCtl({ running: true, statusPhase: "planning", promptSuggestion: "" });
  await sleep(1800);
  const steps = [
    { id: "s1", label: L("列出输出图层", "List the output layers"), title: L("列出输出图层", "List the output layers"), state: "pending", risk: "low", detail: L("读 /obj/forest_scene，找出 WORLD 之后的 OUT_* 节点", "Read /obj/forest_scene and find the OUT_* nodes after WORLD"), tools: ["get_network_structure"], depends_on: [] },
    { id: "s2", label: L("逐层切显示标记并截图", "Flag and capture each layer"), title: L("逐层切显示标记并截图", "Flag and capture each layer"), state: "pending", risk: "low", detail: L("OUT_TERRAIN、OUT_WATER、OUT_WATERFALLS、OUT_BRIDGES、OUT_POWER_WIRES、OUT_INSTANCES", "OUT_TERRAIN, OUT_WATER, OUT_WATERFALLS, OUT_BRIDGES, OUT_POWER_WIRES, OUT_INSTANCES"), tools: ["set_display_flag", "capture_viewport"], depends_on: ["s1"] },
    { id: "s3", label: L("检查 cook 错误", "Check for cook errors"), title: L("检查 cook 错误", "Check for cook errors"), state: "pending", risk: "low", detail: L("整个 /obj/forest_scene 跑一遍 check_errors", "Run check_errors over all of /obj/forest_scene"), tools: ["check_errors"], depends_on: ["s1"] },
    { id: "s4", label: L("显示标记回到 PREVIEW_ALL", "Put the display flag back on PREVIEW_ALL"), title: L("显示标记回到 PREVIEW_ALL", "Put the display flag back on PREVIEW_ALL"), state: "pending", risk: "low", detail: L("恢复成完整场景", "Back to the full scene"), tools: ["set_display_flag"], depends_on: ["s2", "s3"] },
  ];
  const row = {
    index: rows.length, type: "plan", blocks: [],
    payload: { title: L("逐层检查输出图层", "Check each output layer"), overview: L("只读检查：切换显示标记、截图、查错，最后把显示标记恢复原样。", "Read-only check: switch display flags, capture, look for errors, then restore the display flag."), complexity: "low",
      estimated_total_operations: 16, status: "draft", badge: L("4 步 · 简单", "4 steps · simple"), revision: 1, steps, architecture: { nodes: [], connections: [], groups: [] } },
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
  await stream(r, (EN ? [
    "All 6 output layers display on their own. Above are `OUT_TERRAIN` and the restored `PREVIEW_ALL`.", "",
    "`check_errors` looked at 1244 nodes: **0 errors, 12 warnings**, mostly mismatched merge input attributes (e.g. `/obj/forest_scene/PREVIEW_ALL`). They don't affect the display.",
    "The display flag is back on `PREVIEW_ALL`.",
  ] : [
    "6 个输出图层都能单独显示，上面是 `OUT_TERRAIN` 和恢复后的 `PREVIEW_ALL`。", "",
    "`check_errors` 检查了 1244 个节点：**0 个错误，12 个警告**，大多是 merge 的输入属性不一致（比如 `/obj/forest_scene/PREVIEW_ALL`），不影响显示。",
    "显示标记已经回到 `PREVIEW_ALL`。",
  ]).join("\n"), 85);
  r.finish(14, 9100);
  end();
}

/* ---------------- 演示 4：UE 魔法拖尾（真实会话 MagicTrailFX 的压缩回放） ---------------- */
// 用户的话、工具名、Agent 的结论和截图都取自 2026-12-08 在 UE 5.7 里的真实会话；时长压缩过，每轮真实耗时见视频字幕。
const ueOp = (opId: string, badge: string, text: string, paths: string) => ({ kind: "nodeop", opId, app: "unreal", badge, text, paths });

async function ueTurn(r: ReturnType<typeof ai>, steps: [string, string, number, string?][], label: string) {
  const ex = r.add({ kind: "exec", label: "", tools: [], shells: [] });
  for (const [name, arg, ms, detail] of steps) {
    if (name === "think") await think(r, ex, arg, ms);
    else await tool(r, ex, name, arg, ms, detail || "ok");
  }
  ex.label = label;
  r.upd();
}

async function trail(text: string) {
  user(text);
  begin();
  await sleep(600);
  const r = ai();
  await ueTurn(r, [
    ["think", L("先连上 Unreal：现在没有开着的编辑器，新建一个工程来做", "Connect to Unreal first: no editor is open, so create a fresh project"), 900],
    ["run_skill", "ue-niagara", 350, L("已加载 Skill：Niagara 特效", "Loaded skill: Niagara")],
    ["run_skill", "meshy-3d-workflow", 300, L("已加载 Skill：Meshy 3D 资产", "Loaded skill: Meshy 3D assets")],
    ["ue_setup", "MagicTrailFX", 700, L("已新建并打开工程 MagicTrailFX（UE 5.7）", "Created and opened MagicTrailFX (UE 5.7)")],
  ], L("已运行 4 个工具", "Ran 4 tools"));
  const img = r.add({ kind: "meshy", op: "mt-img", tool: "meshy_text_to_image", stage: L("生成图片", "Generating images"), progress: 0, status: "IN_PROGRESS", done: false, ok: true, count: 2, images: [] as any[] });
  for (const [i, src] of [mtConcept1, mtConcept2].entries()) {
    await sleep(1000);
    img.images.push({ index: i, path: abs(src), prompt: L("奇幻楼阁背景 ", "Fantasy temple backdrop ") + (i + 1) });
    r.upd();
  }
  Object.assign(img, { done: true, status: "SUCCEEDED", summary: L("已生成 2 张", "Generated 2 images") });
  r.upd();
  await ueTurn(r, [
    ["ue_import_files", "SourceArt/T_FantasyTemple.png", 400, L("已导入 /Game/MagicFX/Textures/T_FantasyTemple", "Imported /Game/MagicFX/Textures/T_FantasyTemple")],
    ["ue_execute_python", L("搭建 NS_MagicTrail：Trail、Fill、Splats、Sparkles 四层", "Build NS_MagicTrail: Trail, Fill, Splats, Sparkles"), 900],
    ["ue_material_edit", "M_MagicTrail", 600, L("已编辑材质并重新编译，0 个错误", "Edited and recompiled, 0 errors")],
    ["ue_capture_viewport", "CAM_MagicTrail", 600, L("已截图 1280×720", "Captured 1280×720")],
  ], L("已运行 150 个工具", "Ran 150 tools"));
  r.add({ kind: "image", src: abs(mtR1) });
  await stream(r, L("效果在 UE 5.7 里做完了：背景用 Meshy 生成的第一张图，`NS_MagicTrail` 四层粒子，拖尾里透出原色更亮的背景，像用水彩把画面擦亮。关卡已保存。",
    "Done in UE 5.7: the backdrop is the first Meshy image, `NS_MagicTrail` has four layers, and the trail shows the backdrop brighter, like watercolor wiping the picture clean. Level saved."), 110);
  r.finish(150, 412000);
  end();
  (window as any).__turns = ((window as any).__turns || 0) + 1;

  user(await reply());
  begin();
  await sleep(500);
  const r2 = ai();
  await ueTurn(r2, [
    ["think", L("改成按画笔移动距离生成，不动就不出粒子；背景亮度归零，尾迹按屏幕位置采样背景图", "Spawn by brush distance, nothing when still; backdrop at zero, the trail samples it in screen space"), 900],
    ["ue_blueprint_edit", "BP_MagicBrush", 700, L("已编辑并编译，0 个错误", "Edited and compiled, 0 errors")],
    ["ue_material_edit", "M_MagicTrail", 500, L("已编辑材质并重新编译，0 个错误", "Edited and recompiled, 0 errors")],
    ["ue_play", "L_MagicTrail", 600, L("PIE 已启动，日志无错误", "PIE started, no errors in the log")],
    ["ue_capture_viewport", "CAM_MagicTrail", 500, L("已截图 1280×720", "Captured 1280×720")],
  ], L("已运行 57 个工具", "Ran 57 tools"));
  r2.add({ kind: "nodeop_group", ops: [ueOp("7", "~", L("改了蓝图", "Changed a Blueprint"), "/Game/MagicFX/Blueprints/BP_MagicBrush"), ueOp("8", "+1", L("新建了 1 个 actor", "Spawned 1 actor"), "BP_MagicBrush")] });
  r2.add({ kind: "image", src: abs(mtR3) });
  await stream(r2, L("改了两处：尾迹现在跟着鼠标拖动生成；背景默认全黑，只有尾迹扫过的地方才显出那张图。",
    "Two changes: the trail now follows the mouse while you drag, and the backdrop stays black except where the trail passes."), 110);
  r2.finish(57, 168000);
  end();
  (window as any).__turns = ((window as any).__turns || 0) + 1;

  user(await reply());
  begin();
  await sleep(500);
  const r3 = ai();
  await ueTurn(r3, [
    ["think", L("参考里是一团团带扇贝边的云朵；把条带换成大量交叠的云团精灵", "The reference is scalloped puffs; replace the ribbon with many overlapping puff sprites"), 900],
    ["execute_python", L("生成云团贴图集 T_CloudPuff（2×2，4 种轮廓）", "Generate the T_CloudPuff atlas (2×2, 4 shapes)"), 600],
  ], L("已运行 2 个工具", "Ran 2 tools"));
  r3.add({ kind: "image", src: abs(mtPuff) });
  await ueTurn(r3, [
    ["ue_material_edit", "M_MagicPuff", 600, L("已编辑材质并重新编译，0 个错误", "Edited and recompiled, 0 errors")],
    ["ue_execute_python", L("Fill / Splats 换成云团精灵，修复尺寸不生效", "Switch Fill / Splats to puff sprites, fix the size not applying"), 700],
    ["ue_capture_viewport", "CAM_MagicTrail", 500, L("已截图 1280×720", "Captured 1280×720")],
  ], L("已运行 46 个工具", "Ran 46 tools"));
  r3.add({ kind: "image", src: abs(mtR5) });
  await stream(r3, L("尾迹从条带换成了一团团交叠的羽毛状软团，边缘始终是圆弧，不会出现方角。之前的小方点是因为旧初始化模块里的尺寸没生效，已经修好。",
    "The ribbon is now overlapping feathery puffs with round edges, never square corners. The squares came from an old init module whose size never applied; fixed."), 110);
  r3.finish(46, 121000);
  end();
  (window as any).__turns = ((window as any).__turns || 0) + 1;

  user(await reply());
  begin();
  await sleep(500);
  const r4 = ai();
  await ueTurn(r4, [
    ["think", L("按距离生成的模块有 Max Movement Threshold，默认 5000，一帧移动超过它就当成瞬移、不生成粒子", "The distance spawner has Max Movement Threshold (5000); beyond it a frame counts as a teleport and spawns nothing"), 1000],
    ["ue_execute_python", L("Fill、Splats、Sparkles 三层的上限调到 10000000", "Raise the limit to 10000000 on Fill, Splats, Sparkles"), 600],
    ["ue_capture_viewport", L("模拟 16 帧快速甩动", "Simulated 16-frame fast flick"), 600, L("已截图 1280×720", "Captured 1280×720")],
  ], L("已运行 32 个工具", "Ran 32 tools"));
  r4.add({ kind: "image", src: abs(mtR7) });
  await stream(r4, L("修好了。原因是 Max Movement Threshold：画笔一帧移动太远会被当成瞬移，这一帧就不生成粒子。用 16 帧画完一整条 S 形测过，从头到尾都连着。",
    "Fixed. The cause was Max Movement Threshold: a big move in one frame counted as a teleport and spawned nothing. A full S stroke drawn in 16 frames now stays connected."), 110);
  r4.finish(32, 96000);
  end();
  (window as any).__turns = ((window as any).__turns || 0) + 1;

  user(await reply());
  begin();
  await sleep(500);
  const r5 = ai();
  await ueTurn(r5, [
    ["think", L("让新生成的云团从 12% 大小起步、随寿命长到全宽，笔头就自然变尖", "Start new puffs at 12% size and grow them with age, so the head tapers"), 900],
    ["ue_material_edit", "M_MagicPuff", 600, L("已编辑材质并重新编译，0 个错误", "Edited and recompiled, 0 errors")],
    ["ue_capture_viewport", "CAM_MagicTrail", 500, L("已截图 1280×720", "Captured 1280×720")],
  ], L("已运行 9 个工具", "Ran 9 tools"));
  r5.add({ kind: "image", src: abs(mtR9) });
  await stream(r5, L("笔头现在是尖的，往后逐渐变宽。可以在 `M_MagicPuff` 里用 HeadScale、HeadGrowAge 调笔尖有多尖、尖头拖多长。",
    "The head is pointed now and widens behind it. Tune it in `M_MagicPuff` with HeadScale and HeadGrowAge."), 110);
  r5.finish(9, 38000);
  end();
}

const DEMOS: Record<string, (t: string) => Promise<void>> = { build, meshy, plan, trail };

const TITLES: Record<string, string> = EN
  ? { build: "Valley forest scene", meshy: "Fantasy chest asset", plan: "Check each output layer", trail: "Magic trail in UE" }
  : { build: "河谷森林场景", meshy: "奇幻宝箱资产", plan: "逐层检查输出图层", trail: "在UE中做魔法拖尾" };

export function installDemo(name: string) {
  if ((window as any).__demoReady) return;   // StrictMode 下 effect 会跑两次
  rows = [];
  demoReset(TITLES[name] || L("新对话", "New chat"), EN);
  demoCommunityLogin(L("林墨", "Alex Lin"), "artist@example.com");
  useApp.setState({ rows: [] });
  setCtl({ running: false, statusPhase: "", promptSuggestion: "", pendingOps: 0, updateState: "", ctxText: "12.4k / 200.0k",
    activeInstanceLabel: name === "trail" ? "UE 5.7 · MagicTrailFX" : "H21.0 · forest_scene_v2.hip", lang: EN ? "en" : "zh",
    reasoningEffortLabel: L("思考强度 · 中", "Effort · Medium") });
  const w = window as any;
  w.__demoSend = (t: string) => {
    if (replyWaiter) { const r = replyWaiter; replyWaiter = null; r(t); return true; }
    w.__demoDone = false;
    // 真实后端是先返回、再异步推 row；同步推会让首页输入框在清空前就被卸载
    setTimeout(() => void (DEMOS[name] || build)(t).then(() => { w.__demoDone = true; }), 60);
    return true;
  };
  if (name === "trail") setCtl({ connectedApps: [{ id: "unreal", name: "Unreal Engine", label: "UE 5.7 · MagicTrailFX" }] });
  const theme = new URLSearchParams(location.search).get("theme");
  if (theme) setCtl({ appTheme: theme });
  w.__demoCue = (n: string) => { cues.get(n)?.(); cues.delete(n); };
  w.__demoReady = true;
}
