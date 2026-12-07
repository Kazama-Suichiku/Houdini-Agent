# -*- coding: utf-8 -*-
"""插件：接入 Houdini 之外的软件（Unreal Engine…）的扩展包。

每个插件是本包下的一个子包，带一份 plugin.json：

    {
      "id": "unreal",                       与目录名相同
      "name": "Unreal Engine", "name_en": "...",
      "description": "...", "description_en": "...",
      "version": "1.0",
      "tools": "agent_tools",               子模块名：给模型的工具（与 core/app_tools 模块同一套约定：
                                            TOOLS / READONLY / CONFIRM / handle(ctx, name, kwargs)，
                                            可选 on_stop() —— 用户按停止时调用）
      "skills": "skills",                   子目录：插件自带的 SKILL.md 文件夹
      "prompt": "prompt.md",                系统提示词里这个软件的一段（工作规则 + skill 路由），插件启用时拼进去
      "host": "host",                       子模块名：status() -> [str]，每个已连接的实例一行（没连上返回 []）
      "core_tools": ["ue_status", ...],     软件连上后直接放进工具列表的常用工具（其余仍按需 tool_search）
      "default_enabled": true
    }

规则（与内置工具的区别）：
- 插件的工具一律是延迟工具：平时只在 tool_search 的索引里占一行，模型用 tool_search 加载后
  才把完整定义放进请求。
- 插件的 skill 不进「其它 skill」索引；要路由到哪些 skill 写在插件自己的 prompt.md 里。
- 停用的插件：工具、skill、索引行全部不出现；dispatch 也不再路由到它。
- 启用状态保存在 <用户数据目录>/plugins.json（{"disabled": [...], "enabled": [...]}，
  只记与默认值不同的）。同一个文件也存 Houdini 的开关（disabled 里的 "houdini"）和首次选择软件的标记
  （apps_chosen），见 core/apps.py。
"""

from __future__ import annotations

import importlib
import json
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from houdini_agent.utils.app_dirs import data_path
from typing import Any, Dict, List, Optional

_HERE = Path(__file__).resolve().parent
_lock = threading.RLock()
_manifests: Optional[Dict[str, "Plugin"]] = None
_tool_modules: Dict[str, Any] = {}


@dataclass
class Plugin:
    id: str
    name: str
    name_en: str
    description: str
    description_en: str
    version: str
    tools: str = ""
    skills: str = ""
    default_enabled: bool = True
    prompt: str = ""
    host: str = ""
    core_tools: List[str] = field(default_factory=list)
    path: Path = field(default_factory=Path)

    @property
    def skills_dir(self) -> Optional[Path]:
        d = self.path / self.skills if self.skills else None
        return d if d and d.is_dir() else None


# ─────────────────────────── 发现与状态 ───────────────────────────

def _discover() -> Dict[str, Plugin]:
    global _manifests
    with _lock:
        if _manifests is not None:
            return _manifests
        out: Dict[str, Plugin] = {}
        for d in sorted(_HERE.iterdir()):
            mf = d / "plugin.json"
            if not mf.is_file():
                continue
            try:
                raw = json.loads(mf.read_text(encoding="utf-8"))
                pid = str(raw["id"])
                if pid != d.name:
                    raise ValueError("id %r 与目录名 %r 不一致" % (pid, d.name))
                out[pid] = Plugin(
                    id=pid, name=str(raw.get("name") or pid), name_en=str(raw.get("name_en") or raw.get("name") or pid),
                    description=str(raw.get("description") or ""),
                    description_en=str(raw.get("description_en") or raw.get("description") or ""),
                    version=str(raw.get("version") or ""), tools=str(raw.get("tools") or ""),
                    skills=str(raw.get("skills") or ""), default_enabled=bool(raw.get("default_enabled", True)),
                    prompt=str(raw.get("prompt") or ""), host=str(raw.get("host") or ""),
                    core_tools=[str(x) for x in (raw.get("core_tools") or [])],
                    path=d)
            except Exception as e:
                print("[plugins] %s/plugin.json 无效: %s" % (d.name, e))
        _manifests = out
        return out


def state_file() -> Path:
    return data_path("plugins.json")


def _read_state() -> dict:
    try:
        raw = json.loads(state_file().read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def all_plugins() -> List[Plugin]:
    return list(_discover().values())


def get(pid: str) -> Optional[Plugin]:
    return _discover().get(pid)


def is_enabled(pid: str) -> bool:
    p = get(pid)
    if p is None:
        return False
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
    with _lock:
        st = _read_state()
        dis = [x for x in (st.get("disabled") or []) if x != pid]
        ena = [x for x in (st.get("enabled") or []) if x != pid]
        if on != p.default_enabled:
            (ena if on else dis).append(pid)
        f = state_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        st.update(disabled=sorted(dis), enabled=sorted(ena))     # 其余键（Houdini 开关、apps_chosen）原样保留
        f.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


# ─────────────────────────── 工具与 skill ───────────────────────────

def tool_module(pid: str):
    """插件的工具模块（已导入则复用；导入失败返回 None）。不管启用与否。"""
    p = get(pid)
    if p is None or not p.tools:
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
    """工具属于哪个插件（含停用的插件）；内置工具返回 None。"""
    for p in all_plugins():
        if tool_name in tool_names(p.id):
            return p.id
    return None


def enabled_skill_dirs() -> List[tuple]:
    """[(plugin_id, skills 目录)]，只含启用的插件。"""
    return [(p.id, p.skills_dir) for p in enabled_plugins() if p.skills_dir]


def skill_names(pid: str) -> List[str]:
    p = get(pid)
    d = p.skills_dir if p else None
    return sorted(x.name for x in d.iterdir() if (x / "SKILL.md").is_file()) if d else []


def prompt_text(pid: str) -> str:
    """插件在系统提示词里的那一段（prompt.md）；没有则空串。"""
    p = get(pid)
    f = p.path / p.prompt if p and p.prompt else None
    try:
        return f.read_text(encoding="utf-8").strip() if f and f.is_file() else ""
    except OSError:
        return ""


def host_status(pid: str) -> List[str]:
    """插件对应的软件当前连上的实例（每个一行描述）；没连上、没有 host 模块或探测出错都返回 []。"""
    p = get(pid)
    if not p or not p.host or not is_enabled(pid):
        return []
    try:
        mod = importlib.import_module("%s.%s.%s" % (__name__, pid, p.host))
        return [str(x) for x in (mod.status() or [])]
    except Exception as e:
        print("[plugins] %s host status failed: %s" % (pid, e))
        return []


def host_call(pid: str, fn: str, *args, default=None):
    """调插件 host 模块里可选的函数（running / open_targets / open_app）；没有这个函数返回 default，出错抛出。"""
    p = get(pid)
    if not p or not p.host:
        return default
    mod = importlib.import_module("%s.%s.%s" % (__name__, pid, p.host))
    f = getattr(mod, fn, None)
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


def describe(lang: str = "zh") -> List[dict]:
    """设置页用：每个插件的名称、说明、启用状态、工具与 skill 数。"""
    en = lang == "en"
    out = []
    for p in all_plugins():
        out.append({"id": p.id, "name": p.name_en if en else p.name,
                    "description": p.description_en if en else p.description, "version": p.version,
                    "enabled": is_enabled(p.id), "tools": tool_names(p.id), "skills": skill_names(p.id)})
    return out
