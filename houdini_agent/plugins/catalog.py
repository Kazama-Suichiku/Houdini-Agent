# -*- coding: utf-8 -*-
"""插件目录：设置里「插件」页列出的可安装插件。

数据来源：随程序附带 catalog.json（本目录）；启动后后台从公开仓库的同一个文件刷新，
缓存在 <用户数据>/plugin_catalog.json，一天内不重复拉。联网失败就用附带的那份。
远程版本只在 updated 不早于附带版本时采用（避免旧缓存盖掉新程序带的目录）。

条目格式（catalog.json 的 plugins 数组）：
    {
      "id": "playwright",                    安装后的插件 id
      "name": "...", "name_en": "...", "description": "...", "description_en": "...",
      "overview": "...", "overview_en": "...",          可选
      "publisher": "Microsoft", "license": "Apache-2.0", "version": "",
      "repository": "https://github.com/...", "homepage": "...",
      "categories": ["web"], "icon": "brand:playwright",   brand: 打包的官方 logo，见 icons/SOURCES.md
      "featured": true, "added": "2026-12",
      二选一：
      "source": "github:owner/repo[/子目录][@ref]",      从 GitHub 下载（仓库里的清单 + 目录里的元数据）
      "manifest": {"mcpServers": {...}, "hooks": {...}}  不用下载，安装时直接写成 plugin.json
      "preview": {"skills": [{"name", "description"}], "mcpServers": {...}, "hooks": {...}}
                                             可选：安装前在详情页展示的内容（source 类条目用）
    }
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from houdini_agent.utils.app_dirs import data_path

BUNDLED = Path(__file__).resolve().parent / "catalog.json"
REMOTE_URL = "https://raw.githubusercontent.com/Kazama-Suichiku/Houdini-Agent/main/houdini_agent/plugins/catalog.json"
TTL = 24 * 3600

_lock = threading.Lock()
_mem: Dict[str, object] = {"key": None, "data": None}


def cache_file() -> Path:
    return data_path("plugin_catalog.json")


def _valid(data) -> bool:
    return (isinstance(data, dict) and isinstance(data.get("plugins"), list)
            and all(isinstance(e, dict) and e.get("id") and (e.get("source") or e.get("manifest"))
                    for e in data["plugins"]))


def _bundled() -> dict:
    try:
        data = json.loads(BUNDLED.read_text(encoding="utf-8"))
        return data if _valid(data) else {"plugins": []}
    except Exception as e:
        print("[plugins] 附带的 catalog.json 无效:", e)
        return {"plugins": []}


def _cached() -> Tuple[Optional[dict], float]:
    try:
        raw = json.loads(cache_file().read_text(encoding="utf-8"))
        if _valid(raw.get("data")):
            return raw["data"], float(raw.get("fetched") or 0)
    except Exception:
        pass
    return None, 0.0


def data() -> dict:
    """当前生效的目录（附带的，或不更旧的远程缓存）。"""
    f = cache_file()
    try:
        key = (str(f), f.stat().st_mtime_ns)
    except OSError:
        key = (str(f), None)
    with _lock:
        if _mem["key"] == key and _mem["data"] is not None:
            return _mem["data"]       # type: ignore[return-value]
        out = _bundled()
        remote, _ = _cached()
        if remote and str(remote.get("updated") or "") >= str(out.get("updated") or ""):
            out = remote
        _mem.update(key=key, data=out)
        return out


def entries() -> List[dict]:
    return list(data().get("plugins") or [])


def updated() -> str:
    return str(data().get("updated") or "")


def get(cid: str) -> Optional[dict]:
    """目录项；不在精选目录里的再到见过的 MCP Registry 条目里找（见 registry.py）。"""
    e = next((e for e in entries() if e.get("id") == cid), None)
    if e is None and str(cid).startswith("reg-"):
        from houdini_agent.plugins import registry
        e = registry.get(cid)
    return e


def match(source: str) -> str:
    """直接从 GitHub 添加的插件如果正好是目录里某一项的来源，算作目录收录。返回目录 id 或空串。"""
    norm = str(source or "").split("@")[0].lower().rstrip("/")
    for e in entries():
        if e.get("source") and str(e["source"]).split("@")[0].lower().rstrip("/") == norm:
            return str(e["id"])
    return ""


def refresh(force: bool = False) -> str:
    """从公开仓库拉最新目录；返回错误信息（成功为空串）。一天内拉过且不强制就跳过。"""
    _, fetched = _cached()
    if not force and time.time() - fetched < TTL:
        return ""
    try:
        req = urllib.request.Request(REMOTE_URL, headers={"User-Agent": "HoudiniAgent-plugins"})
        with urllib.request.urlopen(req, timeout=20) as r:
            remote = json.loads(r.read(4 * 1024 * 1024).decode("utf-8"))
    except Exception as e:
        return "获取插件目录失败：%s" % e
    if not _valid(remote):
        return "远程插件目录格式不对，继续用本地的"
    f = cache_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"fetched": time.time(), "data": remote}, ensure_ascii=False), encoding="utf-8")
    return ""
