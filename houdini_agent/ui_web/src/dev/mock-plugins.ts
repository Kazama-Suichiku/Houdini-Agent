// 插件目录的 mock（pluginCatalog / pluginDetail / stagePlugin …），有状态：启用、卸载、安装会反映到列表。
// 由 mock-panels.ts 的 mockHandlers 展开引入。
import { emitLocal } from "../bridge";
import type { PluginDetail, PluginInput, PluginMcp, PluginServerState, PluginStage } from "../components/plugins/types";

const signal = (name: string, ...args: unknown[]) => emitLocal("signal", { target: "controller", name, args });
const toast = (s: string) => signal("toast", s);

type Seed = Partial<Omit<PluginDetail, "mcp" | "inputs">> & Pick<PluginDetail, "id" | "name" | "description" | "kinds"> & {
  mcp?: (Omit<PluginMcp, "oauth"> & { oauth?: boolean })[];
  inputs?: Partial<PluginInput>[];
};

// 和后端一样：精选目录 / 内置插件的 "brand:<名字>" 换成打包的官方 logo（data URI）
const BRANDS = import.meta.glob("../../../plugins/icons/*.webp", { eager: true, query: "?inline", import: "default" }) as Record<string, string>;
const brand = (name: string) => BRANDS[`../../../plugins/icons/${name}.webp`] || "";

function mk(s: Seed): PluginDetail {
  const base: PluginDetail = {
    id: s.id, name: s.name, description: s.description, icon: "", publisher: "Houdini Agent", trust: "catalog", kinds: s.kinds,
    categories: [], installed: false, enabled: false, builtin: false, required: false, featured: false, added: "", version: "1.0.0",
    source: "catalog", update_available: false, overview: "", author: "", author_url: "", license: "MIT", homepage: "", repository: "",
    skills: [], hooks: [], mcp: [], tools: 0, runs_commands: false, network: false, files: [], related: [], path: "",
    inputs: [], servers: [], needs_setup: false,
    verify: s.kinds.includes("mcp") ? { status: "connected", date: "2026-12-09", tools: 6 } : { status: "na" },
  };
  const d: PluginDetail = {
    ...base, ...s, verify: s.verify || base.verify,
    mcp: (s.mcp || []).map((m) => ({ oauth: false, ...m })),
    inputs: (s.inputs || []).map((i) => ({ key: "", label: "", description: "", url: "", secret: true, required: true,
      placeholder: "", set: false, from_env: false, value: "", hint: "", ...i })),
  };
  d.runs_commands = d.mcp.some((m) => m.transport === "stdio") || d.hooks.length > 0;
  d.network = d.network || d.mcp.some((m) => m.transport === "http");
  return d;
}

const skill = (name: string, description: string, gh = "") => ({
  name, description, path: `skills/${name}/SKILL.md`, url: gh ? `https://github.com/${gh}/blob/main/skills/${name}/SKILL.md` : "",
});

const HOU_SKILLS: [string, string][] = [
  ["vex-language", "VEX 语法、属性读写、常用函数与性能写法。"], ["sop-modeling", "SOP 程序化建模：多边形、细分、布尔与倒角。"],
  ["terrain-heightfield", "HeightField 地形全流程：噪声、侵蚀、遮罩与散布。"], ["pyro-fx", "Pyro 烟火解算：源、解算器设置与渲染。"],
  ["flip-fluids", "FLIP 流体：发射、碰撞、白水与网格化。"], ["vellum-cloth", "Vellum 布料、绳索、软体与约束。"],
  ["rbd-destruction", "RBD 破碎、约束网络与碎片动力学。"], ["karma-setup", "Karma XPU / CPU 渲染设置与灯光模板。"],
  ["solaris-usd", "Solaris / LOPs 场景组装、USD 层与变体。"], ["materialx", "MaterialX 与 Karma 材质网络。"],
  ["copernicus", "Copernicus 图像处理与贴图烘焙。"], ["kinefx-rigging", "KineFX 骨骼、重定向与动作编辑。"],
  ["apex-rigging", "APEX 绑定图与自动绑定组件。"], ["crowds", "群组模拟：代理、状态机与布局。"],
  ["hda-authoring", "HDA 制作：参数界面、版本与帮助文档。"], ["pdg-tops", "PDG / TOPs 批处理与分布式任务。"],
  ["instancing", "实例化、打包图元与散布。"], ["uv-layout", "UV 展开、排布与接缝。"], ["groom-hair", "毛发生成、引导线与造型。"],
  ["ocean-tools", "海洋光谱、白浪与海面渲染。"], ["procedural-buildings", "程序化建筑：楼层、窗户与屋顶。"],
  ["road-networks", "道路网络与路口生成。"], ["scatter-vegetation", "植被散布与生态分布。"], ["cameras-layout", "相机、镜头与构图。"],
  ["lighting-lookdev", "灯光与 LookDev 场景。"], ["caching", "文件缓存、版本与磁盘管理。"], ["chops-motion", "CHOPs 动作处理与噪声。"],
  ["python-hou", "hou 模块脚本与界面自动化。"], ["debug-network", "排查节点网络的报错与性能。"], ["export-game", "导出到游戏引擎：FBX / USD / LOD。"],
];

let plugins: PluginDetail[] = [
  mk({ id: "core", name: "核心 Skills", description: "Agent 运行所需的基础工作流：运行时、记忆整理、社区发布与 Meshy 3D。", kinds: ["skills"],
    icon: brand("houdini-agent"), trust: "official", installed: true, enabled: true, builtin: true, required: true, source: "builtin", version: "3.0.11",
    categories: ["基础"], path: "C:/Program Files/Houdini Agent/plugins/core",
    skills: [skill("agent-runtime", "回合循环、工具调用约定与后台任务。"), skill("community-publish", "把作品整理成社区帖子并发布。"),
      skill("memory-consolidate", "整理长期记忆：合并重复、修正过期信息。"), skill("meshy-3d-workflow", "Meshy 文生 3D / 图生 3D 并导入场景。")],
    files: [{ path: "plugin.json", size: 412 }, { path: "skills/agent-runtime/SKILL.md", size: 5210 }, { path: "skills/community-publish/SKILL.md", size: 3120 },
      { path: "skills/memory-consolidate/SKILL.md", size: 2480 }, { path: "skills/meshy-3d-workflow/SKILL.md", size: 6890 }] }),
  mk({ id: "houdini", name: "Houdini", description: "节点网络、SOP / VEX、解算、渲染、HDA，通过 Houdini 里的 Bridge 操作场景。", kinds: ["app", "skills"],
    icon: brand("houdini"), trust: "official", installed: true, enabled: true, builtin: true, source: "builtin", version: "3.0.11", tools: 58,
    categories: ["3D", "特效", "程序化"], path: "C:/Program Files/Houdini Agent/plugins/houdini",
    overview: "让 Agent 直接在 Houdini 里工作：读写节点网络、改参数、跑解算、渲染预览、制作 HDA。\n\n- 58 个工具，覆盖 SOP、DOP、LOP、TOP 与 COP\n- 30 个 Skill，按任务自动加载\n- 所有场景改动都进入「待确认」，可整体撤销",
    skills: HOU_SKILLS.map(([n, d]) => skill(n, d)),
    files: [{ path: "plugin.json", size: 1820 }, { path: "bridge/hagent_bridge.py", size: 48211 }, { path: "icon.png", size: 9411 },
      ...HOU_SKILLS.map(([n]) => ({ path: `skills/${n}/SKILL.md`, size: 2000 + n.length * 97 }))], related: ["blender-mcp", "unreal"] }),
  mk({ id: "unreal", name: "Unreal Engine", description: "让 Agent 操作 Unreal 编辑器：关卡、资产、导入、材质、地形、PCG。", kinds: ["app", "skills"],
    icon: brand("epic"), trust: "official", installed: true, enabled: true, builtin: true, source: "builtin", version: "1.4.0", tools: 22,
    categories: ["游戏引擎", "关卡"], path: "C:/Program Files/Houdini Agent/plugins/unreal",
    overview: "通过 Unreal 的 Python 远程执行操作编辑器。需要在工程里启用 **Python Editor Script Plugin** 与 **Remote Execution**。",
    skills: [skill("ue-editor-core", "Unreal Editor Python basics for the ue_* tools."), skill("ue-pcg", "PCG 图与散布。"),
      skill("ue-materials", "材质实例与参数。"), skill("ue-import", "FBX / USD 导入设置。")],
    files: [{ path: "plugin.json", size: 1204 }, { path: "remote/ue_remote.py", size: 22014 }, { path: "skills/ue-editor-core/SKILL.md", size: 4120 }],
    related: ["houdini"] }),
  mk({ id: "filesystem", name: "Filesystem", description: "读写你指定的本地文件夹：列目录、读文件、搜索、移动。", kinds: ["mcp"],
    icon: brand("mcp"), publisher: "Model Context Protocol", featured: true, added: "2026-10", version: "2026.10.1",
    categories: ["文件", "工具"], repository: "https://github.com/modelcontextprotocol/servers", license: "MIT",
    author: "Anthropic", author_url: "https://github.com/modelcontextprotocol",
    mcp: [{ name: "filesystem", transport: "stdio", command: "npx -y @modelcontextprotocol/server-filesystem D:/projects" }], related: ["fetch"] }),
  mk({ id: "fetch", name: "Fetch", description: "抓取网页并转成 Markdown，供 Agent 阅读文档和资料。", kinds: ["mcp"],
    icon: brand("mcp"), publisher: "Model Context Protocol", added: "2026-09", version: "2026.9.0", network: true,
    categories: ["网络", "工具"], repository: "https://github.com/modelcontextprotocol/servers",
    mcp: [{ name: "fetch", transport: "stdio", command: "uvx mcp-server-fetch" }], related: ["filesystem", "playwright"] }),
  mk({ id: "playwright", name: "Playwright", description: "控制浏览器：打开网页、点击、截图，适合查在线文档和测试网页。", kinds: ["mcp"],
    icon: brand("playwright"), publisher: "Microsoft", featured: true, added: "2026-11", version: "0.0.48", network: true,
    categories: ["网络", "浏览器"], repository: "https://github.com/microsoft/playwright-mcp", license: "Apache-2.0", author: "Microsoft",
    mcp: [{ name: "playwright", transport: "stdio", command: "npx @playwright/mcp@latest --headless" }], related: ["fetch"] }),
  mk({ id: "blender-mcp", name: "Blender", description: "连接 Blender，让 Agent 建模、摆场景、导入 Poly Haven 资产。", kinds: ["mcp"],
    icon: brand("blender"), publisher: "ahujasid", featured: true, added: "2026-12-04", version: "1.2.0",
    categories: ["3D", "建模"], repository: "https://github.com/ahujasid/blender-mcp", author: "Siddharth Ahuja", author_url: "https://github.com/ahujasid",
    overview: "Blender MCP 通过一个 Blender 插件和本地 socket 让 Agent 操作 Blender。\n\n1. 在 Blender 里安装 `addon.py`\n2. 在 N 面板点 **Connect to Claude**\n3. 回到这里对话即可",
    mcp: [{ name: "blender", transport: "stdio", command: "uvx blender-mcp" }], related: ["houdini"] }),
  mk({ id: "context7", name: "Context7", description: "查询最新的库与 API 文档，减少过时的代码示例。", kinds: ["mcp"],
    icon: brand("context7"), publisher: "Upstash", added: "2026-08", version: "1.0.0", categories: ["文档"],
    repository: "https://github.com/upstash/context7",
    mcp: [{ name: "context7", transport: "http", command: "https://mcp.context7.com/mcp" }] }),
  mk({ id: "vfx-pipeline", name: "VFX Pipeline Skills", description: "镜头命名、缓存版本、提交渲染农场的工作室流程 Skill，带提交前检查钩子。",
    kinds: ["skills", "hooks"], icon: "lucide:Clapperboard", publisher: "studio-tools", featured: true, added: "2026-11-20", version: "0.6.2",
    source: "github:studio-tools/vfx-agent-skills", categories: ["流程", "渲染"], repository: "https://github.com/studio-tools/vfx-agent-skills",
    author: "studio-tools", author_url: "https://github.com/studio-tools",
    skills: [skill("shot-naming", "按镜头 / 版本命名节点与缓存。", "studio-tools/vfx-agent-skills"),
      skill("farm-submit", "检查并提交 Deadline 渲染任务。", "studio-tools/vfx-agent-skills"),
      skill("cache-versioning", "缓存版本递增与清理。", "studio-tools/vfx-agent-skills")],
    hooks: [{ event: "PreToolUse", matcher: "execute_shell", command: "python hooks/check_farm.py" },
      { event: "SessionStart", matcher: "", command: "python hooks/load_show_env.py --show $SHOW" }], related: ["houdini"] }),
  mk({ id: "meshy-textures", name: "Meshy 贴图工作流", description: "用 Meshy 生成 PBR 贴图并接到 Karma / MaterialX 材质。", kinds: ["skills"],
    icon: brand("meshy"), trust: "official", added: "2026-12-08", version: "1.0.0", categories: ["材质", "AI"],
    repository: "https://github.com/houdini-agent/plugins",
    skills: [skill("meshy-texture-gen", "文字或图片生成 PBR 贴图。", "houdini-agent/plugins"), skill("texture-to-materialx", "把贴图接成 MaterialX 网络。", "houdini-agent/plugins")] }),
  mk({ id: "my-shelf-tools", name: "my-shelf-tools", description: "自己的工具架脚本，转成 Agent 能调用的 Skill。", kinds: ["skills", "hooks"],
    trust: "local", publisher: "本机", installed: true, enabled: false, source: "local:D:\\houdini\\agent_plugins\\my-shelf-tools", version: "0.1.0",
    license: "", path: "D:/houdini/agent_plugins/my-shelf-tools",
    skills: [{ name: "batch-rename", description: "批量重命名选中的节点。", path: "skills/batch-rename/SKILL.md", url: "" }],
    hooks: [{ event: "Stop", matcher: "", command: "powershell -File D:\\houdini\\agent_plugins\\notify.ps1" }],
    files: [{ path: "plugin.json", size: 288 }, { path: "skills/batch-rename/SKILL.md", size: 940 }, { path: "notify.ps1", size: 512 }, { path: "icon.png", size: 3200 }] }),
  mk({ id: "github-mcp", name: "GitHub", description: "读写 Issue、PR 与仓库文件。", kinds: ["mcp"], icon: brand("github"), publisher: "GitHub",
    installed: true, enabled: true, update_available: true, added: "2026-07", version: "0.9.0", categories: ["开发"],
    repository: "https://github.com/github/github-mcp-server", path: "C:/Users/demo/.houdini_agent/plugins/github-mcp",
    mcp: [{ name: "github", transport: "http", command: "https://api.githubcopilot.com/mcp/", oauth: true }], files: [{ path: "plugin.json", size: 350 }],
    verify: { status: "needs_account" } }),
  mk({ id: "brave-search", name: "Brave Search", description: "用 Brave 搜索引擎查网页、新闻和图片。", kinds: ["mcp"], icon: brand("brave"),
    publisher: "Brave", added: "2026-12", categories: ["网络"], repository: "https://github.com/brave/brave-search-mcp-server",
    mcp: [{ name: "brave-search", transport: "stdio", command: "npx -y @brave/brave-search-mcp-server" }],
    inputs: [{ key: "BRAVE_API_KEY", label: "Brave Search API Key", url: "https://api-dashboard.search.brave.com/app/keys",
      description: "在 Brave Search API 控制台免费申请（每月有免费额度）。" }],
    verify: { status: "needs_key", note: "不填 key 也能启动并列出 2 个工具；搜索要 key。" } }),
  mk({ id: "notion", name: "Notion", description: "读写 Notion 页面和数据库：查资料、记笔记、整理任务。", kinds: ["mcp"], icon: brand("notion"),
    publisher: "Notion", added: "2026-12", categories: ["协作"], homepage: "https://developers.notion.com/docs/mcp",
    mcp: [{ name: "notion", transport: "http", command: "https://mcp.notion.com/mcp", oauth: true }], verify: { status: "needs_account" } }),
  mk({ id: "linear", name: "Linear", description: "查询和更新 Linear 的 issue、项目与迭代。", kinds: ["mcp"], icon: brand("linear"),
    publisher: "Linear", added: "2026-12", categories: ["协作"], homepage: "https://linear.app/docs/mcp",
    mcp: [{ name: "linear", transport: "http", command: "https://mcp.linear.app/mcp", oauth: true }], verify: { status: "needs_account" } }),
  mk({ id: "io.github.example/houdini-docs", name: "houdini-docs", description: "社区做的 Houdini 文档检索服务器。", kinds: ["mcp"],
    publisher: "example", trust: "catalog", added: "2026-11", verify: { status: "unverified" },
    mcp: [{ name: "houdini-docs", transport: "stdio", command: "npx -y houdini-docs-mcp" }] }),
];

let sessionConns = [
  { name: "github-mcp", kind: "plugin", plugin: "github-mcp", transport: "http", status: "needs_auth", tool_count: 0, enabled_in_session: true },
  { name: "filesystem", kind: "plugin", plugin: "filesystem", transport: "stdio", status: "connected", tool_count: 14, enabled_in_session: true },
  { name: "linear", kind: "user_config", plugin: "", transport: "http", status: "connected", tool_count: 90, enabled_in_session: false },
  { name: "comfyui", kind: "user_config", plugin: "", transport: "stdio", status: "failed", tool_count: 0, enabled_in_session: true,
    error: "服务器进程已退出：ComfyUI 没在 127.0.0.1:8188 运行" },
];

const serverState = (d: PluginDetail, patch: Partial<PluginServerState> = {}): PluginServerState[] =>
  d.mcp.map((m) => {
    const need = d.inputs.filter((i) => i.required && !i.set).map((i) => i.label);
    return {
      name: m.name, plugin: d.id, kind: m.transport, server: "", oauth: m.oauth, signed_in: false, account: "" as const, missing: need, error: "",
      status: need.length ? "需要配置" : m.oauth ? "需要登录" : "未连接", tools: [], ...patch,
    };
  });

const card = (d: PluginDetail) => {
  const { overview: _o, author: _a, author_url: _u, license: _l, homepage: _h, repository: _r, skills: _s, hooks: _k, mcp: _m, tools: _t,
    runs_commands: _rc, network: _n, files: _f, related: _rel, path: _p, inputs: _i, servers: _sv, ...c } = d;
  return c;
};
const find = (id: string) => plugins.find((p) => p.id === id);

// MCP Registry 长尾（未验证）：虚构的若干条，按名字排序
const REG = Array.from({ length: 137 }, (_, i) => {
  const names = ["Acme Docs", "Blender Asset Hub", "Cloud Render Queue", "Deadline Farm", "Easy Textures", "Frame.io Review",
    "glTF Validator", "Hex Notes", "Image Upscale", "Jira Lite", "Kitsu Pipeline", "Lighting Presets"];
  const n = `${names[i % names.length]}${i >= names.length ? ` ${Math.floor(i / names.length) + 1}` : ""}`;
  return card(mk({ id: `reg-demo-${i}`, name: n, description: `Registry 收录的示例服务器 ${i + 1}（虚构）。`, kinds: ["mcp"],
    publisher: `dev${i % 9}`, trust: "local", verify: { status: "unverified" } }));
}).sort((a, b) => a.name.localeCompare(b.name));
const searchReg = (q: string, limit: number, offset: number) => {
  const hits = REG.filter((c) => !q || `${c.name} ${c.description} ${c.id}`.toLowerCase().includes(q.toLowerCase()));
  return { items: hits.slice(offset, offset + limit), more: hits.length > offset + limit };
};
const update = (id: string, patch: Partial<PluginDetail>) => {
  plugins = plugins.map((p) => (p.id === id ? { ...p, ...patch } : p));
  signal("pluginsChanged");
};

const staged = new Map<string, PluginDetail>();
let tokenSeq = 0;

function stageFrom(source: string): PluginStage {
  if (/fail|error/i.test(source)) return { rid: "", token: "", error: `获取失败：仓库 ${source} 不存在或没有 plugin.json`, detail: null, replaces: "" };
  let d: PluginDetail | undefined;
  if (source.startsWith("catalog:")) d = find(source.slice(8));
  else if (/[\\:]/.test(source) && !/^https?:/i.test(source)) {
    const name = source.split(/[\\/]/).filter(Boolean).pop() || "local-plugin";
    d = mk({ id: name.toLowerCase(), name, description: "本地文件夹里的插件。", kinds: ["skills"], trust: "local", publisher: "本机",
      source: "local:" + source, path: source, skills: [{ name: "example", description: "示例 Skill。", path: "skills/example/SKILL.md", url: "" }],
      files: [{ path: "plugin.json", size: 200 }, { path: "skills/example/SKILL.md", size: 600 }] });
  } else {
    const repo = source.replace(/^https?:\/\/(www\.)?github\.com\//i, "").replace(/\/$/, "");
    const name = repo.split("@")[0].split("/")[1] || repo;
    d = find(name) || mk({ id: name.toLowerCase(), name, description: `来自 GitHub 的插件 ${repo}。`, kinds: ["skills", "mcp"], trust: "local",
      publisher: repo.split("/")[0], source: "github:" + repo, repository: "https://github.com/" + repo.split("@")[0], network: true,
      skills: [skill("readme-skill", "仓库里的示例 Skill。", repo)],
      mcp: [{ name, transport: "stdio", command: `npx -y ${name}-mcp --stdio` }] });
  }
  if (!d) return { rid: "", token: "", error: "目录里没有这个插件：" + source, detail: null, replaces: "" };
  const token = "tok" + ++tokenSeq;
  const next = { ...d, version: d.update_available ? "1.0.0" : d.version };
  staged.set(token, next);
  return { rid: "", token, error: "", detail: next, replaces: d.installed ? d.version : "" };
}

export const pluginHandlers: Record<string, (...a: any[]) => any> = {
  pluginRegistry: (q, limit, offset) => searchReg(String(q || ""), Number(limit) || 30, Number(offset) || 0),
  pluginCatalog: () => ({ plugins: plugins.map(card), updated: "2026-12-09 10:12", error: "" }),
  pluginDetail: (id) => {
    const d = find(id);
    return d ? { ...d, files: d.installed ? d.files : [], servers: d.installed ? (d.servers.length ? d.servers : serverState(d)) : [],
      needs_setup: d.installed && d.inputs.some((i) => i.required && !i.set) } : null;
  },
  setPluginInputs: (id, json) => {
    const vals = JSON.parse(json || "{}");
    const d = find(id);
    if (!d) return;
    update(id, { inputs: d.inputs.map((i) => (i.key in vals ? { ...i, set: !!vals[i.key], hint: vals[i.key] ? "…" + String(vals[i.key]).slice(-4) : "", value: i.secret ? "" : vals[i.key] } : i)), servers: [] });
    toast("已保存");
  },
  testPluginServers: (id, rid) => {
    const d = find(id);
    if (!d) return;
    window.setTimeout(() => {
      const servers = serverState(d).map((s) => (s.status === "未连接" ? { ...s, status: "已连接" as const, server: s.name + "-server",
        tools: ["search", "read_file", "list_dir", "write_file", "move_file", "get_info"] } : s));
      update(id, { servers });
      signal("pluginServers", JSON.stringify({ rid, pid: id, servers, error: "" }));
    }, 1200);
  },
  loginMcpServer: (id, name, rid) => {
    window.setTimeout(() => {
      const d = find(id);
      if (!d) return;
      const servers = serverState(d).map((s) => (s.name === name ? { ...s, status: "已连接" as const, signed_in: true,
        tools: ["get_me", "list_issues", "create_issue", "search_code"] } : s));
      update(id, { servers });
      signal("pluginServers", JSON.stringify({ rid, pid: id, servers, error: "" }));
    }, 2000);
  },
  cancelMcpLogin: () => {},
  sessionConnectors: () => sessionConns,
  setSessionConnector: (name, on) => {
    sessionConns = sessionConns.map((c) => (c.name === name ? { ...c, enabled_in_session: !!on } : c));
    signal("connectorsChanged");
  },
  logoutMcpServer: (id) => update(id, { servers: [] }),
  readPluginFile: (id, rel) => {
    const d = find(id);
    if (!d?.installed) return { ok: false, text: "", error: "插件未安装" };
    if (rel.endsWith(".md")) {
      const name = rel.split("/").slice(-2)[0];
      const s = d.skills.find((k) => k.name === name);
      return { ok: true, error: "", text: `---\nname: ${name}\ndescription: ${s?.description || ""}\n---\n\n# ${name}\n\n${s?.description || ""}\n\n## 步骤\n\n1. 先用 \`get_network_structure\` 看 /obj 下的网络\n2. 按需求创建节点\n3. 检查报错后再汇报\n\n\`\`\`vex\nf@density = fit(@slope, 0, 35, 1, 0);\n\`\`\`\n` };
    }
    return { ok: true, error: "", text: rel.endsWith(".json") ? JSON.stringify({ id: d.id, name: d.name, version: d.version }, null, 2) : `# ${rel}\nprint("hello from ${d.id}")\n` };
  },
  setPluginEnabled: (id, on) => {
    update(id, { enabled: !!on });
    toast((find(id)?.name || id) + (on ? " 已启用" : " 已停用"));
  },
  uninstallPlugin: (id) => {
    const d = find(id);
    if (!d || d.builtin) return;
    if (d.trust === "local") plugins = plugins.filter((p) => p.id !== id);
    else plugins = plugins.map((p) => (p.id === id ? { ...p, installed: false, enabled: false, update_available: false, path: "" } : p));
    signal("pluginsChanged");
    toast(`已卸载 ${d.name}`);
  },
  stagePlugin: (source, rid) => { window.setTimeout(() => signal("pluginStaged", JSON.stringify({ ...stageFrom(String(source)), rid })), 900); },
  updatePlugin: (id, rid) => { window.setTimeout(() => signal("pluginStaged", JSON.stringify({ ...stageFrom("catalog:" + id), rid })), 900); },
  commitPlugin: (token, json) => {
    const d = staged.get(token);
    staged.delete(token);
    if (!d) return;
    const vals = JSON.parse(json || "{}");
    const inputs = d.inputs.map((i) => (vals[i.key] ? { ...i, set: true, hint: "…" + String(vals[i.key]).slice(-4) } : i));
    const installed = { ...d, inputs, servers: [], installed: true, enabled: true, update_available: false,
      path: d.path || `C:/Users/demo/.houdini_agent/plugins/${d.id}`,
      files: d.files.length ? d.files : [{ path: "plugin.json", size: 300 }, ...d.skills.map((s) => ({ path: s.path, size: 1800 }))] };
    plugins = find(d.id) ? plugins.map((p) => (p.id === d.id ? installed : p)) : [...plugins, installed];
    signal("pluginsChanged");
    toast(`已安装 ${d.name}`);
  },
  discardPlugin: (token) => { staged.delete(token); },
  refreshPluginCatalog: () => { window.setTimeout(() => { signal("pluginsChanged"); toast("插件目录已更新"); }, 600); },
  openPluginFolder: (id) => toast("打开文件夹：" + (find(id)?.path || id)),
  openExternalUrl: (url) => { window.open(String(url), "_blank"); },
  pickFolder: () => "D:\\houdini\\agent_plugins\\terrain-helpers",
};
