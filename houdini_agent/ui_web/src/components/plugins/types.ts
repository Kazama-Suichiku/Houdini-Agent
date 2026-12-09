// 插件目录的前后端类型（契约见 controller 的 pluginCatalog / pluginDetail / stagePlugin …）。
export type PluginKind = "app" | "skills" | "mcp" | "hooks";
export type Trust = "official" | "catalog" | "local";   // 官方（随程序附带）/ 目录收录 / 本地或未收录的 GitHub
// 目录项的实测：connected = 实际连上并列出了工具；needs_key = 要用户的 key 才能测完；
// needs_account = 登录即用（OAuth 发现、动态注册客户端、授权页都实测通过，差用户登录）；
// needs_approval = 服务方只接受预先审核过的客户端（不支持动态注册），默认不展示；
// unverified = 只收录没测过（MCP Registry 长尾）；builtin = 内置插件
export type VerifyStatus = "connected" | "needs_key" | "needs_account" | "needs_approval" | "needs_app" | "unverified" | "builtin" | "na";   // na = 只有 Skills，无需连接
export interface Verify { status: VerifyStatus; date?: string; tools?: number; note?: string; note_en?: string }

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
  verify: Verify;
  needs_setup: boolean;       // 已安装但必填的 key 还没填
}

export interface PluginSkill { name: string; description: string; path: string; url: string }   // path: 相对插件目录（已安装时），直接给 readPluginFile
export interface PluginHook { event: string; matcher: string; command: string }
export interface PluginMcp { name: string; transport: "stdio" | "http" | "sse"; command: string; oauth: boolean }
/** 安装时让用户填的值（API key 等）。value 只对非机密项给；机密项已填时 hint 是末 4 位 */
export interface PluginInput {
  key: string; label: string; description: string; url: string;
  secret: boolean; required: boolean; placeholder: string;
  set: boolean; from_env: boolean; value: string; hint: string;
}
export type ServerStatus = "未连接" | "已连接" | "失败" | "需要登录" | "需要配置" | "已禁用";
export interface PluginServerState {
  name: string; plugin: string; kind: string; status: ServerStatus; error: string;
  tools: string[]; server: string; missing: string[]; oauth: boolean; signed_in: boolean;
  /** 社区账号里有没有这个连接器的授权 / key；""：没登录社区账号（只存本机）或不需要凭据 */
  account: "authorized" | "none" | "";
}
export interface PluginServersResult { rid: string; pid: string; servers: PluginServerState[]; error: string }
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
  inputs: PluginInput[];
  servers: PluginServerState[];   // 已安装插件的 MCP 服务器当前状态（不触发连接）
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
