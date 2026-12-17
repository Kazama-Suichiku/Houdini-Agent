// 对话区开发用合成数据：覆盖全部块类型（npm run dev 后访问 /?mock=transcript）。内容均为虚构。
import type { Row } from "../types";
import previewClip from "./demo-assets/preview_clip.webm?url";

const now = Math.floor(Date.now() / 1000);

const svg = (hue: number, label: string) =>
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${hue},45%,62%)"/><stop offset="1" stop-color="hsl(${hue + 40},40%,30%)"/></linearGradient></defs><rect width="640" height="400" fill="url(#g)"/><text x="32" y="368" font-family="sans-serif" font-size="28" fill="white" opacity="0.85">${label}</text></svg>`,
  );

const SWATCH = ["#8a7a66", "#6f7d5c", "#9c6b4e", "#7b8794", "#b9a68a"];
function swatch(i: number) {
  const c = SWATCH[i % SWATCH.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="${c}"/>` +
    `<path d="M0 64H256M0 128H256M0 192H256M64 0V64M192 0V64M128 64V128M32 128V192M160 128V192M96 192V256M224 192V256" stroke="#0003" stroke-width="6"/></svg>`;
  return "data:image/svg+xml;utf8," + encodeURIComponent(svg);
}

const demoPage = "data:text/html;charset=utf-8," + encodeURIComponent(
  `<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;font:16px/1.6 sans-serif;background:#faf7f0;color:#1b1a17}` +
  `header{padding:40px 32px}h1{font:500 40px/1.2 Georgia,serif;margin:0}.e{color:#E85D3A;font-size:12px;letter-spacing:.08em;text-transform:uppercase;font-weight:600}` +
  `.m{margin:0 32px;aspect-ratio:16/9;border-radius:16px;background:linear-gradient(135deg,#b9a68a,#6f7d5c)}` +
  `@media (prefers-color-scheme:dark){body{background:#191915;color:#f2efe6}}</style></head><body><header><div class="e">Houdini HDA</div>` +
  `<h1>程序化石墙生成器</h1><p>沿曲线生成干砌石墙，石块大小、错缝、苔藓都能调。</p></header><div class="m"></div></body></html>`);

export const mockRows: Row[] = [
  { index: 0, type: "user", payload: { text: "做一个带侵蚀的山地地形，再按坡度撒松树。参考图在附件里。", ts: now - 3600, images: [svg(120, "ref 1"), svg(200, "ref 2")] }, blocks: [] },
  {
    index: 1, type: "ai", payload: { hip: "D:/Projects/village/village_v3.hip", ts: now - 3590, done_ts: now - 3540, duration_s: 48.3, tool_calls: 7, turn_tokens: 18400 },
    blocks: [
      {
        kind: "exec", label: "已运行 5 个工具",
        tools: [
          { state: "think", name: "思考", arg: "先看看 /obj 下有没有现成的网络", time: "3.4s", detail: "先看看 **/obj** 下有没有现成的网络。如果是空的，就走 HeightField 全流程：\n\n1. heightfield 底板\n2. noise 叠加山体\n3. erode 做水力 + 热侵蚀" },
          { state: "ok", name: "get_network_structure", arg: "/obj", time: "0.2s", detail: "## /obj\n（空网络）" },
          { state: "ok", name: "run_skill", arg: "terrain-heightfield", time: "0.1s", detail: "已加载 skill 正文 4.2k 字" },
          { state: "think", name: "思考", arg: "底板 2km，分辨率 2m", time: "1.8s", detail: "底板 2km × 2km，网格 2m 够用；侵蚀迭代先给 40 次看速度。" },
          { state: "ok", name: "create_nodes_batch", arg: "heightfield → noise → erode", time: "1.4s", detail: "创建 5 个节点：\n/obj/terrain/heightfield1\n/obj/terrain/hf_noise1\n/obj/terrain/hf_erode1\n/obj/terrain/hf_scatter1\n/obj/terrain/OUT" },
          { state: "warn", name: "set_node_parameter", arg: "hf_erode1 / iterations", time: "0.3s", detail: "参数名不存在：iterations（应为 erodability）" },
          { state: "ok", name: "execute_python", arg: "读取 erodability", time: "0.0s", detail: "0.35" },
          { state: "ok", name: "edit_node_code", arg: "/obj/terrain/mask_by_height", time: "0.2s",
            detail: "已修改 /obj/terrain/mask_by_height/snippet：替换 1 处（首处在第 1 行）",
            diff: { path: "/obj/terrain/mask_by_height · snippet",
                    text: "@@ 1,1\n-f@mask = @height > 120;\n+float h = fit(@height, 80, 160, 0, 1);\n+f@mask = smooth(0, 1, h);\n // 给侵蚀用的遮罩" } },
        ],
        shells: [
          { shellKind: "execute_python", code: "n = hou.node('/obj/terrain/hf_erode1')\nprint(n.parm('erodability').eval())", output: "0.35", error: "", success: true },
        ],
      },
      { kind: "nodeop_group", ops: [
        { kind: "nodeop", opId: "m1", badge: "+5", text: "创建了 5 个节点", paths: "/obj/terrain/heightfield1 · /obj/terrain/hf_noise1 · /obj/terrain/hf_erode1" },
        { kind: "nodeop", opId: "m2", badge: "~", text: "erodability", old: "0.2", new: "0.35", paths: "/obj/terrain/hf_erode1" },
        { kind: "nodeop", opId: "m3", badge: "-1", text: "删除了 1 个节点", paths: "/obj/terrain/_tmp_probe" },
      ] },
      { kind: "prose", md: "地形已经搭好。网络结构如下：\n\n| 节点 | 作用 | 关键参数 |\n|---|---|---|\n| `heightfield1` | 2km × 2km 底板 | grid 2m |\n| `hf_noise1` | 山体噪声 | amp 180 |\n| `hf_erode1` | 水力 + 热侵蚀 | erodability 0.35 |\n\n### 侵蚀强度\n\n侵蚀量大致按 $E = k \\cdot A^{m} S^{n}$ 计算，这里 $k = 0.35$。如果想要更深的冲沟，可以在 /obj/terrain/hf_erode1 上把 **erodability** 提到 0.5，或者：\n\n- 增加迭代次数（更慢）\n- 降低 *thermal* 角度，让碎石堆更平缓\n  - 嵌套项：同时调低 cut angle\n\n> 提示：侵蚀是整个流程里最耗时的一步，调参时先把分辨率降到 4m。\n\n$$\n\\frac{\\partial h}{\\partial t} = U - k A^m S^n\n$$\n\n- [x] 底板\n- [x] 侵蚀\n- [ ] 散布松树\n\n参考 [HeightField 文档](https://www.sidefx.com/docs/houdini/heightfields/index.html)。" },
      { kind: "code", lang: "vex", code: "// 按坡度给松树密度\nfloat slope = volumesample(1, \"slope\", @P);\nf@density = fit(slope, 0, 35, 1, 0);\nif (@density < 0.05) removepoint(0, @ptnum);" },
      { kind: "code", lang: "python", code: "import hou\nfor n in hou.node('/obj/terrain').children():\n    print(n.path(), n.type().name())" },
      { kind: "image", src: svg(30, "viewport") },
      { kind: "video", vid: "v1", src: "D:/proj/render/flip/terrain_turntable.mp4", name: "terrain_turntable.mp4", seq: false, state: "ready",
        play: new URL(previewClip, location.href).href, width: 640, height: 360, fps: 24, duration: 1, audio: false },
      { kind: "video", vid: "v2", src: "D:/proj/render/karma/shot010.####.exr", name: "shot010.####.exr", seq: true, frames: 96, state: "preparing" },
      { kind: "video", vid: "v3", src: "D:/proj/Saved/MovieRenders/Seq_Intro.mov", name: "Seq_Intro.mov", seq: false, state: "error",
        error: "这个视频要先转码才能在对话里播放，但没找到 FFmpeg。装 FFmpeg（加进 PATH）或装 Houdini（自带 hffmpeg）后点「重试」；也可以用系统播放器打开。" },
    ],
  },
  { index: 2, type: "user", payload: { text: "松树太密了，减一半。另外把雪线加上", ts: now - 1800 }, blocks: [] },
  {
    index: 3, type: "ai", payload: { ts: now - 1795, duration_s: 21.0, tool_calls: 3, turn_tokens: 6100, rated: 1 },
    blocks: [
      { kind: "thinking_group", total_dur: "6.2s", segments: 2, collapsed: true, steps: [
        { kind: "thinking_step", dur: "4.0s", preview: "密度减半直接改 scatter 的 density 缩放", text: "密度减半直接改 scatter 的 density 缩放即可，不用动 VEX。" },
        { kind: "thinking_step", dur: "2.2s", preview: "雪线用高度 + 坡度混合", text: "雪线用高度 + 坡度混合做一个 mask，然后在材质里混合。" },
      ] },
      { kind: "todo", items: [
        { id: "1", text: "调低散布密度", status: "done" },
        { id: "2", text: "高度 + 坡度做雪线 mask", status: "in_progress" },
        { id: "3", text: "重新 cook 并截图确认", status: "pending" },
      ] },
      { kind: "nodeop", opId: "n9", badge: "~", text: "density_scale", old: "0.8", new: "0.4", paths: "/obj/terrain/hf_scatter1" },
      { kind: "confirm", cid: "c1", name: "delete_node", arg: "/obj/terrain/old_trees", state: "pending" },
      { kind: "confirm", cid: "c0", name: "create_node", arg: "geo · geo1", state: "confirmed" },
      { kind: "askq", qid: "q1", state: "pending", questions: [
        { id: "season", prompt: "雪线希望出现在什么高度？", options: [{ id: "low", label: "低（~800m）" }, { id: "mid", label: "中（~1400m）" }, { id: "high", label: "高（~2000m）" }] },
        { id: "extra", prompt: "还需要哪些附加效果？", allow_multiple: true, options: [{ id: "fog", label: "山谷雾" }, { id: "rock", label: "裸岩" }, { id: "river", label: "河流" }] },
      ] },
      { kind: "steer", text: "顺便把相机挪到东南方向" },
      { kind: "plugin_suggest", ids: ["brave-search", "fetch"], reason: "要查网页资料，目前没有装搜索连接器" },
      { kind: "community_publish", cid: "cp1", mode: "publish", post_id: "", meta_only: false, title: "程序化石墙生成器",
        summary: "沿曲线生成干砌石墙：石块大小、错缝、苔藓都能调，带场景面板。", tags: ["hda", "procedural", "architecture"],
        app: "houdini", app_version: "21.0.440", agent_version: "3.0.4",
        provenance: { generated_by_agent: true, host: "Houdini 21.0.440", scene: "stone_wall.hip", tools_used: ["create_nodes_batch", "create_wrangle_node", "save_as_hda", "save_scene_panel"], published_from: "app" },
        files: [{ name: "stone_wall.hda", size: 182344 }, { name: "stone_wall_demo.hiplc", size: 2483012 }],
        site_files: 7, site_bytes: 4821000, total_bytes: 7486356, preview: demoPage, cover: svg(30, "cover"), draft: "",
        warnings: [], state: "pending", progress: 0, stage: "", error: "", post_url: "", post_status: "" },
      { kind: "community_publish", cid: "cp2", mode: "publish", title: "松林散布工具", summary: "按坡度和高度撒松树。", tags: ["scatter"],
        app: "houdini", files: [{ name: "pine_scatter.hda", size: 92344 }], site_files: 3, site_bytes: 1821000, total_bytes: 1913344,
        preview: demoPage, cover: "", warnings: ["没有封面（site/cover.png|jpg|webp），列表里会用默认图"], provenance: {},
        state: "uploading", progress: 46, stage: "上传", error: "" },
      { kind: "community_publish", cid: "cp3", mode: "update", post_id: "k3x9a2b1", title: "程序化石墙生成器", summary: "修复了转角处石块重叠。",
        tags: ["hda"], app: "houdini", files: [], site_files: 7, site_bytes: 4821000, total_bytes: 4821000, preview: demoPage, provenance: {},
        state: "done", progress: 100, post_url: "https://houdini-agent.com/community/post.html?id=k3x9a2b1", post_status: "pending" },
      { kind: "community_thread", cid: "ct1", category: "question", title: "Vellum 布料在碰撞体边缘一直抖，怎么调都停不下来",
        body: "**想做的**：布料落在桌角上静止。\n\n**做了什么**：Substeps 加到 10，Constraint Iterations 200。\n\n**实际结果**：边缘一直抖，见截图。\n\n![视口截图](D:/shots/viewport.png)\n\nHoudini 21.0.440，碰撞体是 VDB 转回来的多边形。",
        tags: ["vellum", "cloth"], images: [{ name: "viewport.png", size: 412000, url: svg(210, "viewport") }],
        attachments: [{ name: "cloth_table.hiplc", size: 2483012 }], state: "pending", progress: 0, stage: "", error: "", thread_url: "", thread_id: 0 },
      { kind: "prose", md: "密度已经从 0.8 降到 0.4，雪线 mask 正在做。" },
    ],
  },
  { index: 4, type: "user", payload: { text: "生成几张松林概念图，然后做个 3D 松树", ts: now - 900 }, blocks: [] },
  {
    index: 5, type: "ai", payload: { ts: now - 895, duration_s: 96.4, tool_calls: 2 },
    blocks: [
      { kind: "concept", token: "concept1", phase: "done", prompt: "阿尔卑斯松林，晨雾，体积光，写实", images: [{ image: svg(100, "1") }, { image: svg(140, "2") }, { image: svg(160, "3") }, { image: svg(90, "4") }], selected: [], progress: 100, note: "生成结果 · 4 张，已回传给你挑选", count: 4, mode: "image", model: "nano-banana" },
      { kind: "meshy", op: "img1", tool: "meshy_text_to_image", stage: "完成", progress: 100, status: "SUCCEEDED", done: true, ok: true, thumb: "",
        summary: "已生成 4 张", count: 4, images: [0, 1, 2, 3].map((i) => ({ index: i, path: swatch(i), prompt: "石墙贴图 " + i })) },
      { kind: "meshy", op: "img2", tool: "meshy_image_to_image", stage: "生成图片", progress: 50, status: "IN_PROGRESS", done: false, ok: true, thumb: "",
        summary: "", count: 2, backgroundable: true, images: [{ index: 0, path: swatch(4), prompt: "灰泥" }] },
      { kind: "meshy", op: "op-77", tool: "meshy_image_to_3d", stage: "纹理烘焙", progress: 62, status: "IN_PROGRESS", done: false, ok: true, thumb: "", summary: "", backgroundable: true },
      { kind: "meshy", op: "op-76", tool: "meshy_rig", stage: "完成", progress: 100, status: "SUCCEEDED", done: true, ok: true, thumb: "", summary: "已完成绑定：骨骼 24 根，已导入到 /obj/pine_rig" },
      { kind: "compaction", state: "running" },
      { kind: "compaction", state: "done", before_tokens: 852600, after_tokens: 34800 },
      { kind: "compaction", state: "done", before_tokens: 160000, after_tokens: 150000, ineffective: true },
      { kind: "compaction", state: "failed", before_tokens: 160000 },
      { kind: "exec", label: "已运行 2 个工具", tools: [
        { state: "ok", name: "create_node", arg: "/obj/walls · cop2net", time: "0.3s", detail: "ok" },
        { state: "stopped", name: "execute_python", arg: "烘焙石墙贴图", time: "", detail: "已停止（执行中被中断，可能已部分生效）" },
      ] },
      { kind: "confirm", cid: "c9", name: "delete_node", arg: "/obj/old_walls", state: "stopped" },
      { kind: "confirm", cid: "c10", name: "delete_node", arg: "/obj/old_walls", state: "expired" },
      { kind: "confirm", cid: "c11", name: "open_houdini", arg: "", state: "expired", launch: { app: "houdini", title: "打开 Houdini？", detail: "" } },
      { kind: "askq", qid: "q9", state: "expired", questions: [] },
      { kind: "prose", md: "你停止了回复", notice: "stopped" },
    ],
  },
  {
    index: 6, type: "plan", payload: {
      title: "森林场景完整流程", overview: "从地形到渲染的 5 步计划：地形、散布、材质、灯光、Karma 渲染。", complexity: "medium",
      estimated_total_operations: 42, status: "draft", badge: "5 steps · medium", revision: 1,
      steps: [
        { id: "s1", label: "地形与侵蚀", title: "地形与侵蚀", state: "pending", risk: "low", detail: "HeightField 底板 + 噪声 + 侵蚀", tools: ["create_nodes_batch"], depends_on: [] },
        { id: "s2", label: "松树散布", title: "松树散布", state: "pending", risk: "medium", detail: "按坡度和高度控制密度", sub_steps: ["scatter", "copy to points"], depends_on: ["s1"] },
        { id: "s3", label: "雪线材质", title: "雪线材质", state: "pending", risk: "low", depends_on: ["s1"] },
        { id: "s4", label: "灯光", title: "灯光", state: "pending", risk: "low", depends_on: ["s2", "s3"] },
        { id: "s5", label: "Karma 渲染", title: "Karma 渲染", state: "pending", risk: "high", expected_result: "1080p 预览图", depends_on: ["s4"] },
      ],
      architecture: { nodes: [], connections: [], groups: [] },
    }, blocks: [],
  },
  { index: 7, type: "user", payload: { text: "按计划执行", ts: now - 60 }, blocks: [] },
  {
    index: 8, type: "ai", payload: { ts: now - 55 },
    blocks: [
      { kind: "planstream", title: "灯光细化", overview: "补光与体积雾", steps: [{ title: "主光" }, { title: "补光" }, { title: "体积雾" }], architecture: { nodes: [], connections: [] } },
      { kind: "exec", label: "正在运行 2 个工具…", tools: [
        { state: "think", name: "思考", arg: "先建主光再调体积", time: "2.0s", detail: "先建主光再调体积。" },
        { state: "ok", name: "create_node", arg: "/stage · distantlight", time: "0.4s", detail: "ok" },
        { state: "run", name: "capture_viewport", arg: "1280×720", time: "", detail: "", t0: now - 40, progress: "正在编译着色器（新工程首次打开或启用了新插件时会比较久）" },
      ], shells: [] },
      { kind: "mystery_kind", foo: 1 },
      { kind: "prose", md: "错误：上游接口超时（504）", notice: "error", hint: "网络不稳定时可以稍后点「重新生成」再试。" },
    ],
  },
];
