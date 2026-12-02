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
      "default_enabled": true
    }

规则（与内置工具的区别）：
- 插件的工具一律是延迟工具：平时只在 tool_search 的索引里占一行，模型用 tool_search 加载后
  才把完整定义放进请求。
- 插件的 skill 不进系统提示词，由插件工具的描述指过去（run_skill 照常可用）。
- 停用的插件：工具、skill、索引行全部不出现；dispatch 也不再路由到它。
- 启用状态保存在 <LOCALAPPDATA>/HoudiniAgent/plugins.json（{"disabled": [...], "enabled": [...]}，
  只记与默认值不同的）。
"""

from __future__ import annotations

import importlib
import json
import os
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_HERE = Path(__file__).resolve().parent
_lock = threading.RLock()
_manifests: Optional[Dict[str, "Plugin"]] = None
_tool_modules: Dict[str, Any] = {}
_listeners: List[Any] = []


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
                    path=d)
            except Exception as e:
                print("[plugins] %s/plugin.json 无效: %s" % (d.name, e))
        _manifests = out
        return out


def state_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HoudiniAgent" / "plugins.json"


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
        f.write_text(json.dumps({"disabled": sorted(dis), "enabled": sorted(ena)}, ensure_ascii=False, indent=2),
                     encoding="utf-8")
    for cb in list(_listeners):
        try:
            cb(pid, on)
        except Exception:
            traceback.print_exc()


def on_change(cb) -> None:
    """启用状态变化时回调 cb(plugin_id, enabled)。"""
    if cb not in _listeners:
        _listeners.append(cb)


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


def all_skill_names() -> set:
    """所有插件（含停用）自带的 skill 名。"""
    return {n for p in all_plugins() for n in skill_names(p.id)}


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
