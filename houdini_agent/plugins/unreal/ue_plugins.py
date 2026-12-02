# -*- coding: utf-8 -*-
"""App 侧：UE 插件的查看与启用 / 禁用。

UE 的 Python 接口只能读插件信息（PluginBlueprintLibrary），不能启用。编辑器「插件」窗口勾选时，
实际做的是改工程 .uproject 的 Plugins 列表，再重启编辑器——这里做同样的事。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_CACHE: Dict[str, Dict[str, dict]] = {}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _scan_dir(root: Path, source: str, out: Dict[str, dict]) -> None:
    if not root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        # 不进入插件自己的 Binaries / Intermediate / Content 等大目录
        dirnames[:] = [d for d in dirnames if d not in ("Binaries", "Intermediate", "Content", "Resources",
                                                       "Source", "Shaders", "Config", "Saved", "ThirdParty")]
        for fn in filenames:
            if not fn.endswith(".uplugin"):
                continue
            p = Path(dirpath) / fn
            try:
                d = _read_json(p)
            except Exception:
                continue
            name = p.stem
            mods = d.get("Modules") or []
            plugin_dir = p.parent
            has_bin = (plugin_dir / "Binaries").is_dir()
            out.setdefault(name, {
                "name": name, "friendly_name": d.get("FriendlyName") or name,
                "category": d.get("Category") or "", "description": (d.get("Description") or "")[:300],
                "source": source, "path": str(p),
                "enabled_by_default": bool(d.get("EnabledByDefault")),
                "experimental": bool(d.get("IsExperimentalVersion")) or "Experimental" in p.parts,
                "beta": bool(d.get("IsBetaVersion")),
                "has_code": bool(mods),
                # 工程插件带 C++ 模块却没有编译产物：启用后要先编译工程
                "needs_build": source == "project" and bool(mods) and not has_bin,
                "dependencies": [x.get("Name") for x in d.get("Plugins") or [] if x.get("Enabled", True)],
            })


def available(engine_dir: str, project: str = "") -> Dict[str, dict]:
    """引擎与工程里所有可用的插件（按名字）。引擎部分按引擎目录缓存。"""
    key = os.path.normcase(str(engine_dir))
    if key not in _CACHE:
        eng: Dict[str, dict] = {}
        _scan_dir(Path(engine_dir) / "Plugins", "engine", eng)
        _CACHE[key] = eng
    out = dict(_CACHE[key])
    if project:
        proj: Dict[str, dict] = {}
        _scan_dir(Path(project).parent / "Plugins", "project", proj)
        out.update(proj)                     # 工程里的同名插件优先
    return out


def project_entries(project: str) -> Dict[str, bool]:
    """.uproject 里显式写了的插件：名字 → 是否启用。"""
    d = _read_json(Path(project))
    return {str(x.get("Name")): bool(x.get("Enabled", True)) for x in d.get("Plugins") or [] if x.get("Name")}


def set_enabled(project: str, enable: List[str], disable: List[str], plugins: Dict[str, dict]) -> Tuple[List[str], List[str]]:
    """改 .uproject 的 Plugins 列表（保留其它内容与 UE 的制表符缩进）。返回 (改了的说明, 错误)。"""
    errors = []
    for n in list(enable) + list(disable):
        if n not in plugins:
            close = [k for k in plugins if n.lower() in k.lower()][:5]
            errors.append("没有插件 %s%s" % (n, ("（是不是：%s）" % "、".join(close)) if close else ""))
    if set(enable) & set(disable):
        errors.append("同一个插件不能既启用又禁用：%s" % "、".join(sorted(set(enable) & set(disable))))
    if errors:
        return [], errors
    path = Path(project)
    data = _read_json(path)
    entries = data.setdefault("Plugins", [])
    by_name = {str(x.get("Name")): x for x in entries if isinstance(x, dict)}
    changes = []
    for n, on in [(n, True) for n in enable] + [(n, False) for n in disable]:
        cur = by_name.get(n)
        default_on = plugins[n]["enabled_by_default"]
        was = bool(cur.get("Enabled", True)) if cur else default_on
        if was == on:
            continue
        if cur is not None:
            cur["Enabled"] = on
        else:
            cur = {"Name": n, "Enabled": on}
            entries.append(cur)
            by_name[n] = cur
        changes.append(("启用 " if on else "禁用 ") + n)
    if changes:
        text = json.dumps(data, ensure_ascii=False, indent="\t") + "\n"
        if b"\r\n" in path.read_bytes():
            text = text.replace("\n", "\r\n")
        path.write_bytes(text.encode("utf-8"))          # 写字节：文本模式在 Windows 上会把 \r\n 写成 \r\r\n
    return changes, []


def enabled_now(project: str, plugins: Dict[str, dict]) -> Dict[str, bool]:
    """按 .uproject 与插件默认值算出每个插件当前是否启用（不含依赖带出来的）。"""
    entries = project_entries(project) if project else {}
    return {n: entries.get(n, p["enabled_by_default"]) for n, p in plugins.items()}


def search(plugins: Dict[str, dict], query: str = "", only: Optional[set] = None, limit: int = 50) -> List[dict]:
    words = [w for w in str(query or "").lower().split() if w]
    rows = []
    for p in plugins.values():
        if only is not None and p["name"] not in only:
            continue
        hay = " ".join((p["name"], p["friendly_name"], p["category"], p["description"])).lower()
        if all(w in hay for w in words):
            score = sum(3 if w in p["name"].lower() else 1 for w in words)
            rows.append((-score, p["name"], p))
    rows.sort()
    return [p for _, _, p in rows[:limit]]
