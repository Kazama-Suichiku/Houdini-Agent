# -*- coding: utf-8 -*-
"""插件：给 Agent 打包 Skills、工具（MCP 服务器）、钩子和元数据的扩展包。

两类来源：
- 内置插件：本包下的子目录（houdini、unreal…），随程序发布。只有内置插件可以带 Python 代码
  （tools / host / prompt），它们就是「软件」（kind="app"）。
- 安装的插件：<用户数据目录>/plugins/<id>/，从插件目录、GitHub 仓库或本地文件夹添加（见 install.py）。
  只能带三样东西：Skills（SKILL.md 文件夹，纯文本）、MCP 服务器（独立进程）、钩子（命令）。

清单 plugin.json（也认 Claude Code 的 .claude-plugin/plugin.json）：

    {
      "id": "my-plugin",                    小写字母/数字/.-_；Claude Code 格式用 "name"
      "name": "显示名", "name_en": "...",   Claude Code 格式可用 "displayName"
      "description": "...", "description_en": "...",
      "overview": "长说明（Markdown）", "overview_en": "...",   缺省读 README.md
      "version": "1.0", "license": "MIT",
      "author": {"name": "...", "url": "..."},   或字符串
      "homepage": "https://...", "repository": "https://github.com/...",
      "categories": ["modeling", "pipeline"],
      "icon": "icon.png" | "lucide:Box" | "brand:github",   brand: 打包的官方 logo（plugins/icons/）
      "skills": "skills",                   SKILL.md 文件夹所在目录（缺省 skills/）
      "mcpServers": {...} | ".mcp.json",    与 mcp_servers.json 同格式（缺省读 .mcp.json）
      "hooks": {...} | "hooks/hooks.json",  与 hooks.json 同格式，也认 Claude Code 的嵌套格式（缺省 hooks/hooks.json）
      "inputs": [{"key": "API_KEY", "label": "...", "url": "去哪拿", "secret": true, "required": true}],
                                            安装时让用户填的值，MCP 配置里写 ${API_KEY}；存本机加密（secret_store）

      以下只对内置插件生效：
      "kind": "app",                        软件：在首页 / 首次选择里出现，可打开、显示连接状态
      "tools": "agent_tools",               子模块：TOOLS / READONLY / CONFIRM / handle(ctx, name, kwargs)，可选 on_stop()；
                                            可选 PARALLEL（能和同轮其它只读调用一起执行的工具名集合，或 (name, args) -> bool）、
                                            LANE_SLOTS（同一软件同时处理几个调用，默认 1），见 utils/tool_concurrency
      "prompt": "prompt.md",                系统提示词里这个软件的一段（含 skill 路由）
      "host": "host",                       子模块：status() / running() / open_targets() / open_app()，
                                            可选 on_enabled(on)（启停时调用）
      "core_tools": [...],                  软件连上后直接放进工具列表的常用工具
      "default_enabled": true,
      "required": false                     不能停用（核心 Skills）
    }

命令和路径里的 ${PLUGIN_ROOT} / ${CLAUDE_PLUGIN_ROOT} 换成插件目录，其余 ${VAR} 取环境变量。

规则：
- 内置插件的工具一律是延迟工具（tool_search 加载）。
- 带 prompt.md 的插件自己在提示词里路由 skill，它的 skill 不进「其它 skill」索引；其余插件的 skill 照常进索引。
- 停用的插件：工具、skill、MCP 服务器、钩子、提示词全部不出现。
- 启用状态存在 <用户数据目录>/plugins.json（{"disabled": [...], "enabled": [...]}，只记与默认值不同的；
  同一文件还存首次选择软件的标记 apps_chosen，见 core/apps.py）。
"""

from __future__ import annotations

import base64
import importlib
import json
import os
import re
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from houdini_agent.utils.app_dirs import data_path

_HERE = Path(__file__).resolve().parent
_lock = threading.RLock()
_cache: Dict[str, Any] = {"key": None, "plugins": {}}
_tool_modules: Dict[str, Any] = {}
_gen = 0          # 启停 / 安装 / 卸载每次加一：会话按它判断要不要重建工具和提示词，MCP / 钩子按它重读配置

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
HOOK_EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop", "SessionStart")
MANIFESTS = ("plugin.json", ".claude-plugin/plugin.json")
INSTALL_INFO = ".install.json"

# 类别：id → (中文, English)。清单里可以写这些 id，也可以写任意文字（原样显示）
CATEGORIES = {
    "app": ("软件", "Apps"), "modeling": ("建模", "Modeling"), "fx": ("特效与解算", "FX & simulation"),
    "rendering": ("渲染与材质", "Rendering & materials"), "animation": ("动画与绑定", "Animation & rigging"),
    "pipeline": ("流程与工具", "Pipeline & tools"), "game": ("游戏开发", "Game development"),
    "ai3d": ("AI 生成", "AI generation"), "dev": ("开发", "Development"), "web": ("网页与浏览器", "Web & browser"),
    "data": ("数据与知识", "Data & knowledge"), "productivity": ("效率", "Productivity"), "design": ("设计", "Design"),
    "assets": ("素材库", "Asset libraries"), "communication": ("沟通协作", "Communication"),
    "sales": ("销售与营销", "Sales & marketing"), "finance": ("金融", "Finance"), "commerce": ("电商", "Commerce"),
    "legal": ("法律", "Legal"), "health": ("医疗健康", "Health"), "education": ("教育", "Education"),
    "media": ("媒体娱乐", "Media & entertainment"), "travel": ("旅行", "Travel"),
}


def installed_root() -> Path:
    return data_path("plugins")


def generation() -> int:
    return _gen


def bump() -> None:
    """插件集合或启停状态变了：清掉缓存，让会话 / MCP / 钩子下次重读。"""
    global _gen
    with _lock:
        _gen += 1
        _cache["key"] = None


@dataclass
class Plugin:
    id: str
    name: str
    name_en: str
    description: str
    description_en: str
    version: str = ""
    path: Path = field(default_factory=Path)
    builtin: bool = False
    kind: str = ""                       # "app" = 软件
    overview: str = ""
    overview_en: str = ""
    license: str = ""
    author: str = ""
    author_url: str = ""
    homepage: str = ""
    repository: str = ""
    categories: List[str] = field(default_factory=list)
    icon: str = ""
    skills: str = ""
    mcp: Dict[str, dict] = field(default_factory=dict)       # 已替换 ${PLUGIN_ROOT}；inputs 的 ${KEY} 留到启动时
    inputs: List[dict] = field(default_factory=list)
    hooks: Dict[str, List[dict]] = field(default_factory=dict)
    default_enabled: bool = True
    required: bool = False               # 内置且不能停用（核心 Skills）
    tools: str = ""
    prompt: str = ""
    host: str = ""
    core_tools: List[str] = field(default_factory=list)
    install: Dict[str, Any] = field(default_factory=dict)   # .install.json：source / sha / installed_at / catalog

    @property
    def skills_dir(self) -> Optional[Path]:
        d = self.path / self.skills if self.skills else None
        return d if d and d.is_dir() else None

    @property
    def is_app(self) -> bool:
        return self.kind == "app"


# ─────────────────────────── 清单解析 ───────────────────────────

def find_manifest(d: Path) -> Optional[Path]:
    for rel in MANIFESTS:
        f = d / rel
        if f.is_file():
            return f
    return None


_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand(s: Any, root: Path, keep: tuple = ()) -> Any:
    """${PLUGIN_ROOT} / ${CLAUDE_PLUGIN_ROOT} → 插件目录；keep 里的（插件的 inputs）原样留到启动时再换；
    其它 ${VAR} → 环境变量（没有则留空串）。"""
    if isinstance(s, str):
        def sub(m):
            k = m.group(1)
            if k in ("PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
                return str(root)
            if k in keep:
                return m.group(0)
            return os.environ.get(k, "")
        return _VAR.sub(sub, s)
    if isinstance(s, list):
        return [_expand(x, root, keep) for x in s]
    if isinstance(s, dict):
        return {k: _expand(v, root, keep) for k, v in s.items()}
    return s


INPUT_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def parse_inputs(v: Any) -> List[dict]:
    """清单的 inputs：用户安装时填的值（API key、目录…），MCP 配置里用 ${KEY} 引用。
    [{"key", "label", "label_en", "description", "description_en", "url"（去哪拿 key）,
      "secret"（默认 true，界面打码）, "required"（默认 true）, "default", "placeholder"}]"""
    out = []
    for x in v if isinstance(v, list) else []:
        if not isinstance(x, dict) or not INPUT_KEY.match(str(x.get("key") or "")):
            continue
        label = str(x.get("label") or x["key"])
        desc = str(x.get("description") or "")
        out.append({
            "key": str(x["key"]), "label": label, "label_en": str(x.get("label_en") or label),
            "description": desc, "description_en": str(x.get("description_en") or desc),
            "url": _url(x.get("url")), "secret": bool(x.get("secret", True)),
            "required": bool(x.get("required", True)), "default": str(x.get("default") or ""),
            "placeholder": str(x.get("placeholder") or ""),
        })
    return out


def _read_json(f: Path) -> Any:
    return json.loads(f.read_text(encoding="utf-8-sig") or "{}")


def _inside(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if p != root.resolve() and root.resolve() not in p.parents:
        raise ValueError("路径 %r 不在插件目录内" % rel)
    return p


def _section(raw: dict, key: str, default_file: str, root: Path) -> Any:
    """清单里的 mcpServers / hooks：可以直接写对象，也可以写插件内文件的相对路径；都没有就读默认文件。"""
    v = raw.get(key)
    if isinstance(v, (dict, list)):
        return v
    f = _inside(root, v) if isinstance(v, str) and v else root / default_file
    return _read_json(f) if f.is_file() else {}


def parse_mcp(obj: Any, root: Path, keep: tuple = ()) -> Dict[str, dict]:
    servers = obj.get("mcpServers", obj) if isinstance(obj, dict) else {}
    out = {}
    for name, cfg in (servers or {}).items():
        if isinstance(cfg, dict) and (cfg.get("command") or cfg.get("url")):
            out[str(name)] = _expand(dict(cfg), root, keep)
    return out


def parse_hooks(obj: Any, root: Path) -> Dict[str, List[dict]]:
    """扁平格式 {"PreToolUse": [{"matcher", "command", "timeout"}]} 和 Claude Code 的嵌套格式
    {"PreToolUse": [{"matcher", "hooks": [{"type": "command", "command"}]}]} 都认；不支持的事件丢掉。"""
    hooks = obj.get("hooks", obj) if isinstance(obj, dict) else {}
    out: Dict[str, List[dict]] = {}
    for ev in HOOK_EVENTS:
        rows = []
        for h in (hooks.get(ev) or []) if isinstance(hooks, dict) else []:
            if not isinstance(h, dict):
                continue
            inner = h.get("hooks") if isinstance(h.get("hooks"), list) else [h]
            for x in inner:
                if isinstance(x, dict) and x.get("command") and x.get("type", "command") == "command":
                    row = {"matcher": str(h.get("matcher") or x.get("matcher") or ""),
                           "command": _expand(str(x["command"]), root)}
                    if x.get("timeout"):
                        row["timeout"] = x["timeout"]
                    rows.append(row)
        if rows:
            out[ev] = rows
    return out


def _person(v: Any) -> tuple:
    if isinstance(v, dict):
        return str(v.get("name") or ""), str(v.get("url") or "")
    return str(v or ""), ""


def _url(v: Any) -> str:
    if isinstance(v, dict):
        v = v.get("url")
    s = str(v or "").strip()
    if s.startswith("git+"):
        s = s[4:]
    if s.endswith(".git"):
        s = s[:-4]
    return s if s.startswith(("https://", "http://")) else ""


def _readme(root: Path) -> str:
    for n in ("README.md", "readme.md", "README"):
        f = root / n
        if f.is_file():
            try:
                return f.read_text(encoding="utf-8", errors="replace")[:20000]
            except OSError:
                return ""
    return ""


def load_manifest(root: Path, builtin: bool = False) -> Plugin:
    """读一个插件目录。出错抛 ValueError（带原因）。"""
    mf = find_manifest(root)
    if mf is None:
        raise ValueError("没有 plugin.json")
    try:
        raw = _read_json(mf)
    except Exception as e:
        raise ValueError("plugin.json 解析失败: %s" % e)
    if not isinstance(raw, dict):
        raise ValueError("plugin.json 必须是对象")
    pid = str(raw.get("id") or raw.get("name") or "").strip()
    if not ID_RE.match(pid):
        raise ValueError("插件 id %r 不合法（小写字母、数字、. - _，最长 64）" % pid)
    display = str(raw.get("displayName") or (raw.get("name") if raw.get("id") else "") or pid)
    desc = str(raw.get("description") or "")
    author, author_url = _person(raw.get("author"))
    skills = raw.get("skills")
    skills = str(skills) if isinstance(skills, str) and skills else ("skills" if (root / "skills").is_dir() else "")
    if skills:
        _inside(root, skills)
    try:
        inputs = parse_inputs(raw.get("inputs"))
        mcp = parse_mcp(_section(raw, "mcpServers", ".mcp.json", root), root, tuple(i["key"] for i in inputs))
        hooks = parse_hooks(_section(raw, "hooks", "hooks/hooks.json", root), root)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("mcpServers / hooks 读取失败: %s" % e)
    cats = raw.get("categories")
    p = Plugin(
        id=pid, name=display, name_en=str(raw.get("name_en") or display),
        description=desc, description_en=str(raw.get("description_en") or desc),
        version=str(raw.get("version") or ""), path=root, builtin=builtin,
        overview=str(raw.get("overview") or ""), overview_en=str(raw.get("overview_en") or raw.get("overview") or ""),
        license=str(raw.get("license") or ""), author=author, author_url=author_url,
        homepage=_url(raw.get("homepage")), repository=_url(raw.get("repository")),
        categories=[str(x) for x in cats] if isinstance(cats, list) else [],
        icon=str(raw.get("icon") or ""), skills=skills, mcp=mcp, hooks=hooks, inputs=inputs,
    )
    if builtin:
        p.kind = str(raw.get("kind") or "")
        p.tools = str(raw.get("tools") or "")
        p.prompt = str(raw.get("prompt") or "")
        p.host = str(raw.get("host") or "")
        p.core_tools = [str(x) for x in (raw.get("core_tools") or [])]
        p.default_enabled = bool(raw.get("default_enabled", True))
        p.required = bool(raw.get("required", False))
    else:
        info = root / INSTALL_INFO
        try:
            p.install = _read_json(info) if info.is_file() else {}
        except Exception:
            p.install = {}
    return p


# ─────────────────────────── 发现与状态 ───────────────────────────

def _discover() -> Dict[str, Plugin]:
    root = installed_root()
    key = (str(root), _gen)
    with _lock:
        if _cache["key"] == key:
            return _cache["plugins"]
        out: Dict[str, Plugin] = {}
        for d in sorted(_HERE.iterdir(), key=lambda d: ({"core": 0, "houdini": 1}.get(d.name, 2), d.name)):
            if not d.is_dir() or not (d / "plugin.json").is_file():
                continue
            try:
                p = load_manifest(d, builtin=True)
                if p.id != d.name:
                    raise ValueError("id %r 与目录名 %r 不一致" % (p.id, d.name))
                out[p.id] = p
            except Exception as e:
                print("[plugins] 内置插件 %s 无效: %s" % (d.name, e))
        if root.is_dir():
            for d in sorted(root.iterdir()):
                if not d.is_dir() or d.name.startswith("."):
                    continue
                try:
                    p = load_manifest(d)
                    if p.id != d.name:
                        raise ValueError("id %r 与目录名 %r 不一致" % (p.id, d.name))
                    if p.id in out:
                        raise ValueError("与内置插件同名")
                    out[p.id] = p
                except Exception as e:
                    print("[plugins] %s 无效: %s" % (d, e))
        _cache.update(key=key, plugins=out)
        return out


def state_file() -> Path:
    return data_path("plugins.json")


def _read_state() -> dict:
    try:
        raw = json.loads(state_file().read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write_state(st: dict) -> None:
    f = state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def all_plugins() -> List[Plugin]:
    return list(_discover().values())


def get(pid: str) -> Optional[Plugin]:
    return _discover().get(pid)


def is_enabled(pid: str) -> bool:
    p = get(pid)
    if p is None:
        return False
    if p.required:
        return True
    st = _read_state()
    if pid in (st.get("disabled") or []):
        return False
    if pid in (st.get("enabled") or []):
        return True
    return p.default_enabled


def enabled_plugins() -> List[Plugin]:
    return [p for p in all_plugins() if is_enabled(p.id)]


def set_enabled(pid: str, on: bool) -> None:
    p = get(pid)
    if p is None:
        raise KeyError("没有插件 %s" % pid)
    if p.required and not on:
        raise ValueError("%s 不能停用" % p.name)
    with _lock:
        st = _read_state()
        dis = [x for x in (st.get("disabled") or []) if x != pid]
        ena = [x for x in (st.get("enabled") or []) if x != pid]
        if on != p.default_enabled:
            (ena if on else dis).append(pid)
        st.update(disabled=sorted(dis), enabled=sorted(ena))     # 其余键（apps_chosen…）原样保留
        _write_state(st)
    bump()
    try:
        host_call(pid, "on_enabled", on)          # 软件插件随启停部署 / 清理自己放到外部软件里的文件
    except Exception as e:
        print("[plugins] %s on_enabled failed: %s" % (pid, e))


def forget(pid: str) -> None:
    """卸载后清掉它在状态文件里的记录。"""
    with _lock:
        st = _read_state()
        st["disabled"] = [x for x in (st.get("disabled") or []) if x != pid]
        st["enabled"] = [x for x in (st.get("enabled") or []) if x != pid]
        _write_state(st)


# ─────────────────────────── 工具与 skill ───────────────────────────

def tool_module(pid: str):
    """内置插件的工具模块（已导入则复用；导入失败返回 None）。不管启用与否。"""
    p = get(pid)
    if p is None or not p.builtin or not p.tools:
        return None
    with _lock:
        if pid in _tool_modules:
            return _tool_modules[pid]
        try:
            mod = importlib.import_module("%s.%s.%s" % (__name__, pid, p.tools))
        except Exception as e:
            print("[plugins] %s 工具模块加载失败: %s" % (pid, e))
            traceback.print_exc()
            mod = None
        _tool_modules[pid] = mod
        return mod


def _schemas(mod) -> List[dict]:
    tools = getattr(mod, "TOOLS", None) or []
    if callable(tools):
        tools = tools()
    return list(tools or [])


def _tool_name(t: dict) -> str:
    return str((t.get("function") or {}).get("name") or "")


def tool_names(pid: str) -> List[str]:
    mod = tool_module(pid)
    return [_tool_name(t) for t in _schemas(mod)] if mod else []


def enabled_tool_modules() -> List[Any]:
    return [m for m in (tool_module(p.id) for p in enabled_plugins()) if m is not None]


def owner_of(tool_name: str) -> Optional[str]:
    """工具属于哪个内置插件（含停用的）；其它工具返回 None。"""
    for p in all_plugins():
        if p.tools and tool_name in tool_names(p.id):
            return p.id
    return None


def enabled_skill_dirs() -> List[tuple]:
    """[(plugin_id, skills 目录)]，只含启用的插件，内置在前。"""
    return [(p.id, p.skills_dir) for p in enabled_plugins() if p.skills_dir]


def skills_in(p: Plugin) -> List[str]:
    d = p.skills_dir
    return sorted(x.name for x in d.iterdir()
                  if not x.name.startswith((".", "_")) and (x / "SKILL.md").is_file()) if d else []


def skill_names(pid: str) -> List[str]:
    p = get(pid)
    return skills_in(p) if p else []


def routes_own_skills(pid: str) -> bool:
    """插件在自己的 prompt.md 里路由 skill（UE）：它的 skill 不进「其它 skill」索引。"""
    p = get(pid)
    return bool(p and p.builtin and p.prompt)


def prompt_text(pid: str) -> str:
    """内置插件在系统提示词里的那一段（prompt.md）；没有则空串。"""
    p = get(pid)
    f = p.path / p.prompt if p and p.builtin and p.prompt else None
    try:
        return f.read_text(encoding="utf-8").strip() if f and f.is_file() else ""
    except OSError:
        return ""


def _host_module(p: Plugin):
    return importlib.import_module("%s.%s.%s" % (__name__, p.id, p.host))


def host_status(pid: str) -> List[str]:
    """插件对应的软件当前连上的实例（每个一行描述）；没连上、没有 host 模块或探测出错都返回 []。"""
    p = get(pid)
    if not p or not p.builtin or not p.host or not is_enabled(pid):
        return []
    try:
        return [str(x) for x in (_host_module(p).status() or [])]
    except Exception as e:
        print("[plugins] %s host status failed: %s" % (pid, e))
        return []


def host_call(pid: str, fn: str, *args, default=None):
    """调内置插件 host 模块里可选的函数（running / open_targets / open_app）；没有这个函数返回 default，出错抛出。"""
    p = get(pid)
    if not p or not p.builtin or not p.host:
        return default
    f = getattr(_host_module(p), fn, None)
    return default if f is None else f(*args)


def stop_all() -> None:
    """用户按停止：通知启用的插件（例如让 UE 中断正在跑的 Python）。"""
    for m in enabled_tool_modules():
        fn = getattr(m, "on_stop", None)
        if fn:
            try:
                fn()
            except Exception:
                pass


# ─────────────────────────── MCP 与钩子 ───────────────────────────

def server_name(pid: str, name: str) -> str:
    """插件带的 MCP 服务器在工具名里的前缀：与插件同名就用插件 id，否则 <插件>-<服务器>。"""
    return pid if name == pid else "%s-%s" % (pid, name)


def _secret_ns(pid: str) -> str:
    return "plugin:" + pid


def input_values(pid: str) -> Dict[str, str]:
    from houdini_agent.utils import secret_store
    return {k: str(v) for k, v in secret_store.get_all(_secret_ns(pid)).items()}


def set_inputs(pid: str, values: Dict[str, Any]) -> None:
    """保存用户填的值（空串 = 清掉）。只收清单里声明过的键。登录了社区账号时同步到账号（换电脑自动带上）。"""
    from houdini_agent.utils import secret_store
    p = get(pid)
    if p is None:
        raise ValueError("没有插件 %s" % pid)
    keys = {i["key"] for i in p.inputs}
    clean = {k: (str(v).strip() or None) for k, v in (values or {}).items() if k in keys and v is not None}
    if clean:
        secret_store.update(_secret_ns(pid), clean)
        bump()
        from houdini_agent.community import vault_sync
        vault_sync.push_inputs(pid, clean)


def drop_inputs(pid: str) -> None:
    """卸载时删本机的值；账号里的保留（重装或换电脑后自动带上）。"""
    from houdini_agent.utils import secret_store
    secret_store.drop(_secret_ns(pid))


def resolve_inputs(p: Plugin) -> tuple:
    """({KEY: 值}, [没填的必填项的显示名])。值依次取：用户填的 → 同名环境变量 → 清单里的 default。"""
    saved = input_values(p.id) if p.inputs else {}
    vals, missing = {}, []
    for i in p.inputs:
        v = saved.get(i["key"]) or os.environ.get(i["key"], "") or i["default"]
        vals[i["key"]] = v
        if not v and i["required"]:
            missing.append(i["label"])
    return vals, missing


def input_state(p: Plugin, lang: str = "zh") -> List[dict]:
    """给界面：每项的说明、是否已填；不是机密的项带上当前值，机密项只给末 4 位。"""
    saved = input_values(p.id) if p.inputs else {}
    en = lang == "en"
    out = []
    for i in p.inputs:
        v = saved.get(i["key"], "")
        env = bool(not v and os.environ.get(i["key"]))
        out.append({
            "key": i["key"], "label": i["label_en"] if en else i["label"],
            "description": i["description_en"] if en else i["description"],
            "url": i["url"], "secret": i["secret"], "required": i["required"],
            "placeholder": i["placeholder"] or i["default"],
            "set": bool(v), "from_env": env,
            "value": "" if i["secret"] else v,
            "hint": ("…" + v[-4:]) if (i["secret"] and len(v) >= 8) else "",
        })
    return out


def mcp_servers() -> Dict[str, dict]:
    """启用的插件带的 MCP 服务器 {服务器名: 配置}（配置里多一个 "plugin" 键）。
    inputs 的 ${KEY} 在这里换成用户填的值；必填项没填的服务器带 "_missing"，不会去连接。"""
    out = {}
    for p in enabled_plugins():
        vals, missing = resolve_inputs(p) if p.inputs else ({}, [])
        for name, cfg in p.mcp.items():
            cfg = _fill(cfg, vals) if p.inputs else cfg
            row = {**cfg, "plugin": p.id}
            if missing:
                row["_missing"] = missing
            out[server_name(p.id, name)] = row
    return out


def _fill(cfg: dict, vals: Dict[str, str]) -> dict:
    """把服务器配置里的 ${KEY} 换成值；env / headers 里换完是空的（可选项没填）直接去掉，交给服务器自己的默认值。"""
    out = _sub(cfg, vals)
    for k in ("env", "headers"):
        if isinstance(out.get(k), dict):
            out[k] = {n: x for n, x in out[k].items() if not (isinstance(x, str) and x.strip() in ("", "Bearer"))}
    return out


def _sub(v: Any, vals: Dict[str, str]) -> Any:
    if isinstance(v, str):
        return _VAR.sub(lambda m: vals.get(m.group(1), os.environ.get(m.group(1), "")), v)
    if isinstance(v, list):
        return [_sub(x, vals) for x in v]
    if isinstance(v, dict):
        return {k: _sub(x, vals) for k, x in v.items()}
    return v


def hooks() -> Dict[str, List[dict]]:
    """启用的插件带的钩子，按事件合并（每条多一个 "plugin" 键；命令的工作目录是插件目录）。"""
    out: Dict[str, List[dict]] = {}
    for p in enabled_plugins():
        for ev, rows in p.hooks.items():
            out.setdefault(ev, []).extend({**h, "plugin": p.id, "cwd": str(p.path)} for h in rows)
    return out


# ─────────────────────────── 给界面的描述 ───────────────────────────

def kinds(p: Plugin) -> List[str]:
    out = []
    if p.is_app:
        out.append("app")
    if skills_in(p):
        out.append("skills")
    if p.mcp:
        out.append("mcp")
    if p.hooks:
        out.append("hooks")
    return out


def category_label(c: str, lang: str) -> str:
    pair = CATEGORIES.get(c)
    return (pair[1] if lang == "en" else pair[0]) if pair else c


def icon_uri(p: Plugin) -> str:
    """icon 字段 → 界面能直接用的值：lucide:Name 原样；brand:名字 和 https 地址见 icon_cache；
    插件内图片转成 data URI（≤256 KB）。"""
    from houdini_agent.plugins import icon_cache
    ic = p.icon.strip()
    if not ic or ic.startswith(("lucide:", "brand:", "https://", "data:image/")):
        return icon_cache.uri(ic)
    try:
        f = _inside(p.path, ic)
        mime = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".webp": "image/webp"}.get(f.suffix.lower())
        if mime and f.is_file() and f.stat().st_size <= 256 * 1024:
            return "data:%s;base64,%s" % (mime, base64.b64encode(f.read_bytes()).decode("ascii"))
    except (OSError, ValueError):
        pass
    return ""


def describe(lang: str = "zh") -> List[dict]:
    """CLI / 诊断用的简表：每个插件的名称、说明、启用状态、工具与 skill。"""
    en = lang == "en"
    return [{"id": p.id, "name": p.name_en if en else p.name,
             "description": p.description_en if en else p.description, "version": p.version,
             "builtin": p.builtin, "enabled": is_enabled(p.id), "kinds": kinds(p),
             "tools": tool_names(p.id), "skills": skill_names(p.id), "mcp": sorted(p.mcp),
             "hooks": sorted(p.hooks)} for p in all_plugins()]
