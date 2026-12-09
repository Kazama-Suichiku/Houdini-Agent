// 插件目录的前后端类型（契约见 controller 的 pluginCatalog / pluginDetail / stagePlugin …）。
export type PluginKind = "app" | "skills" | "mcp" | "hooks";
export type Trust = "official" | "catalog" | "local";   // 官方（随程序附带）/ 目录收录 / 本地或未收录的 GitHub

export interface PluginCard {
  id: string;
  name: string;
  description: string;
  icon: string;               // "" | "lucide:<IconName>" | "data:image/..." | "https://..."
  publisher: string;
  trust: Trust;
  kinds: PluginKind[];
  categories: string[];
  installed: boolean;
  enabled: boolean;
  builtin: boolean;           // 内置：不能卸载
  required: boolean;          // 必需（核心 Skills）：也不能停用
  featured: boolean;
  added: string;              // YYYY-MM 或 YYYY-MM-DD
  version: string;
  source: string;             // "builtin" | "github:owner/repo[/sub][@ref]" | "local:D:\path" | "catalog"
  update_available: boolean;
}

export interface PluginSkill { name: string; description: string; path: string; url: string }   // path: 相对插件目录（已安装时），直接给 readPluginFile
export interface PluginHook { event: string; matcher: string; command: string }
export interface PluginMcp { name: string; transport: "stdio" | "http"; command: string }
export interface PluginFile { path: string; size: number }

export interface PluginDetail extends PluginCard {
  overview: string;
  author: string; author_url: string;
  license: string; homepage: string; repository: string;
  skills: PluginSkill[];
  hooks: PluginHook[];
  mcp: PluginMcp[];
  tools: number;
  runs_commands: boolean;
  network: boolean;
  files: PluginFile[];
  related: string[];
  path: string;
}

export interface PluginStage {
  rid: string;                // stagePlugin / updatePlugin 传入的请求 id，原样带回
  token: string;
  error: string;
  detail: PluginDetail | null;
  replaces: string;
}

export interface PluginCatalog { plugins: PluginCard[]; updated: string; error: string }
export interface PluginFileText { ok: boolean; text: string; error: string }
