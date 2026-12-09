# -*- coding: utf-8 -*-
"""「插件」页要的数据：卡片列表、详情、插件目录里的文件。已安装的插件和目录条目合在一起，同 id 只出现一次。"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional

from houdini_agent import plugins
from houdini_agent.plugins import catalog, icon_cache, install

PUBLISHER = "Houdini Agent"
REPO_BLOB = "https://github.com/Kazama-Suichiku/Houdini-Agent/blob/main/houdini_agent/plugins/%s/%s"
MAX_READ = 512 * 1024
MAX_FILES = 500


def _loc(obj: Any, key: str, en: bool) -> str:
    """dict 或 Plugin 的 key / key_en。"""
    get = obj.get if isinstance(obj, dict) else (lambda k, d="": getattr(obj, k, d))
    return str((get(key + "_en", "") if en else "") or get(key, "") or "")


def _gh_parts(source: str) -> Optional[Dict[str, str]]:
    try:
        spec = install.parse_source(source[7:] if source.startswith("github:") else source)
    except install.InstallError:
        return None
    return spec if spec["type"] == "github" else None


def _command_line(cfg: dict) -> str:
    if cfg.get("url"):
        return str(cfg["url"])
    parts = [str(cfg.get("command") or "")] + [str(a) for a in (cfg.get("args") or [])]
    return " ".join(shlex.quote(p) if re.search(r"\s", p) else p for p in parts)


def _mcp_rows(servers: Dict[str, dict]) -> List[dict]:
    from houdini_agent.core.app_tools import mcp_external as mx
    return [{"name": n, "transport": mx._transport_type(c), "command": _command_line(c),
             "oauth": bool(c.get("url")) and mx._uses_oauth(c)}
            for n, c in sorted(servers.items())]


def _server_states(pid: str) -> List[dict]:
    """已安装插件的 MCP 服务器此刻的状态（不触发连接；没连过的显示“未连接”）。"""
    from houdini_agent.core.app_tools import mcp_external as mx
    from houdini_agent.core import mcp_oauth
    out = []
    for name, cfg in sorted(plugins.mcp_servers().items()):
        if cfg.get("plugin") != pid:
            continue
        s = mx._servers.get(name)
        if s is not None and s.cfg == cfg:
            out.append(mx._state(s))
            continue
        remote = bool(cfg.get("url"))
        oauth = remote and mx._uses_oauth(cfg)
        out.append({"name": name, "plugin": pid, "kind": mx._transport_type(cfg),
                    "status": "需要配置" if cfg.get("_missing") else "未连接", "error": "", "tools": [],
                    "server": "", "missing": list(cfg.get("_missing") or []), "oauth": oauth,
                    "signed_in": oauth and mcp_oauth.signed_in(str(cfg["url"]))})
    return out


def _verify(entry: Optional[dict]) -> Dict[str, Any]:
    """目录项的实测记录：{"status": connected / needs_key / needs_account / needs_app / unverified, "date", "tools", "note"}。"""
    if entry is not None and "mcp" not in _entry_kinds(entry):
        return {"status": "na"}                 # 只有 Skills：没有要连的东西
    v = (entry or {}).get("verify")
    if not isinstance(v, dict) or not v.get("status"):
        return {"status": "unverified"}
    return {"status": str(v["status"]), "date": str(v.get("date") or ""), "tools": int(v.get("tools") or 0),
            "note": str(v.get("note") or ""), "note_en": str(v.get("note_en") or v.get("note") or "")}


def _input_rows_preview(raw: Any, lang: str) -> List[dict]:
    en = lang == "en"
    return [{"key": i["key"], "label": i["label_en"] if en else i["label"],
             "description": i["description_en"] if en else i["description"], "url": i["url"],
             "secret": i["secret"], "required": i["required"], "placeholder": i["placeholder"] or i["default"],
             "set": False, "from_env": False, "value": "", "hint": ""}
            for i in plugins.parse_inputs(raw)]


def _hook_rows(hooks: Dict[str, List[dict]]) -> List[dict]:
    return [{"event": ev, "matcher": str(h.get("matcher") or ""), "command": str(h.get("command") or "")}
            for ev in plugins.HOOK_EVENTS for h in hooks.get(ev, [])]


def _trust(p: Optional[plugins.Plugin], entry: Optional[dict]) -> str:
    if p is not None and p.builtin:
        return "official"
    if p is None or p.install.get("catalog"):
        # Registry 长尾没有经过审核：和本地 / 未收录的 GitHub 插件一样，不给目录的勾
        return "catalog" if entry is not None and not entry.get("registry") else "local"
    return "local"


# ─────────────────────────── 卡片 ───────────────────────────

def _card_installed(p: plugins.Plugin, entry: Optional[dict], lang: str) -> dict:
    en = lang == "en"
    publisher = PUBLISHER if p.builtin else (p.author or (entry or {}).get("publisher") or "")
    src = "builtin" if p.builtin else str(p.install.get("source") or "")
    if not publisher:
        gh = _gh_parts(src) if src.startswith("github:") else None
        publisher = gh["owner"] if gh else ""
    return {
        "id": p.id, "name": _loc(p, "name", en), "description": _loc(p, "description", en),
        "icon": (_entry_icon(entry) if entry else "") or plugins.icon_uri(p),
        "publisher": publisher, "trust": _trust(p, entry),
        "kinds": plugins.kinds(p), "categories": [plugins.category_label(c, lang) for c in p.categories],
        "installed": True, "enabled": plugins.is_enabled(p.id), "builtin": p.builtin, "required": p.required,
        "featured": bool((entry or {}).get("featured")), "added": str((entry or {}).get("added") or ""),
        "version": p.version, "source": src, "update_available": install.update_available(p),
        "verify": {"status": "builtin"} if p.builtin else _verify(entry) if entry else {"status": "na" if not p.mcp else "unverified"},
        "needs_setup": bool(p.inputs) and bool(plugins.resolve_inputs(p)[1]),
    }


def _entry_icon(e: dict) -> str:
    """目录条目的图标：精选目录是打包的官方 logo（brand:），Registry 条目是缓存的远程图标（没缓存时后台去取）。"""
    return icon_cache.uri(e.get("icon"), e.get("icon_alts") or ())


def _entry_kinds(e: dict) -> List[str]:
    man = e.get("manifest") or {}
    pre = e.get("preview") or {}
    out = []
    if pre.get("skills"):
        out.append("skills")
    if man.get("mcpServers") or pre.get("mcpServers"):
        out.append("mcp")
    if man.get("hooks") or pre.get("hooks"):
        out.append("hooks")
    return out


def _card_entry(e: dict, lang: str) -> dict:
    en = lang == "en"
    return {
        "id": e["id"], "name": _loc(e, "name", en) or e["id"], "description": _loc(e, "description", en),
        "icon": _entry_icon(e), "publisher": str(e.get("publisher") or ""), "trust": _trust(None, e),
        "kinds": _entry_kinds(e), "categories": [plugins.category_label(c, lang) for c in (e.get("categories") or [])],
        "installed": False, "enabled": False, "builtin": False, "required": False,
        "featured": bool(e.get("featured")), "added": str(e.get("added") or ""), "version": str(e.get("version") or ""),
        "source": "catalog", "update_available": False, "verify": _verify(e), "needs_setup": False,
    }


def cards(lang: str = "zh") -> List[dict]:
    """内置（核心、Houdini、UE…）在前，然后是安装的插件，最后是目录里还没装的。"""
    out, seen = [], set()
    for p in plugins.all_plugins():
        entry = catalog.get(p.install.get("catalog") or "") if not p.builtin and p.install.get("catalog") else None
        out.append(_card_installed(p, entry, lang))
        seen.add(p.id)
    for e in catalog.entries():
        if e["id"] not in seen:
            out.append(_card_entry(e, lang))
    return out


def registry_cards(query: str, lang: str = "zh", limit: int = 30, offset: int = 0) -> dict:
    """MCP Registry 长尾（未验证）的卡片：在线按需搜索 / 翻页，不跟着 cards() 发给界面。
    {"items", "more"（后面还有）, "error"（联网失败时）}"""
    from houdini_agent.plugins import registry
    try:
        rows, more = registry.search(query, limit, offset)
    except Exception as e:
        return {"items": [], "more": False, "error": "查询 MCP Registry 失败：%s" % e}
    installed = {p.install.get("catalog") for p in plugins.all_plugins() if not p.builtin}
    return {"items": [_card_entry(e, lang) for e in rows if e["id"] not in installed], "more": more, "error": ""}


# ─────────────────────────── 详情 ───────────────────────────

def _skill_rows(p: plugins.Plugin) -> List[dict]:
    from houdini_agent.skills import _parse_skill_md
    d = p.skills_dir
    if d is None:
        return []
    src = str(p.install.get("source") or "")
    gh = _gh_parts(src) if src.startswith("github:") else None
    rows = []
    for name in plugins.skills_in(p):
        md = d / name / "SKILL.md"
        rec, _ = _parse_skill_md(md)
        desc = str(((rec or {}).get("frontmatter") or {}).get("description") or "")
        rel = md.relative_to(p.path).as_posix()
        if p.builtin:
            url = REPO_BLOB % (p.id, rel)
        elif gh and p.install.get("sha"):
            orig = "SKILL.md" if p.install.get("single_skill") else rel     # 单个 skill 安装时挪进了 skills/<name>/
            url = "https://github.com/%s/%s/blob/%s/%s" % (gh["owner"], gh["repo"], p.install["sha"],
                                                           "/".join(x for x in (gh["sub"], orig) if x))
        else:
            url = ""
        rows.append({"name": name, "description": desc, "path": rel, "url": url})
    return rows


def _files(p: plugins.Plugin) -> List[dict]:
    out = []
    for f in sorted(p.path.rglob("*")):
        if len(out) >= MAX_FILES:
            break
        rel = f.relative_to(p.path).as_posix()
        if not f.is_file() or rel == plugins.INSTALL_INFO or "__pycache__" in rel:
            continue
        try:
            out.append({"path": rel, "size": f.stat().st_size})
        except OSError:
            pass
    return out


def _related(pid: str, cats: List[str], lang: str) -> List[str]:
    out = []
    for c in cards(lang):
        if c["id"] != pid and set(c["categories"]) & set(cats):
            out.append(c["id"])
    return out[:4]


def _common(card: dict, lang: str) -> dict:
    return {**card, "overview": "", "author": "", "author_url": "", "license": "", "homepage": "", "repository": "",
            "skills": [], "hooks": [], "mcp": [], "tools": 0, "files": [], "path": "", "inputs": [], "servers": [],
            "related": _related(card["id"], card["categories"], lang)}


def detail(pid: str, lang: str = "zh") -> Optional[dict]:
    en = lang == "en"
    p = plugins.get(pid)
    entry = catalog.get(pid)
    if p is not None:
        if p.builtin:
            entry = None
        elif p.install.get("catalog"):
            entry = catalog.get(p.install["catalog"])
        d = _common(_card_installed(p, entry, lang), lang)
        overview = _loc(p, "overview", en) or (plugins._readme(p.path) if not p.builtin else "")
        d.update(overview=overview, author=p.author, author_url=p.author_url, license=p.license,
                 homepage=p.homepage, repository=p.repository or (entry or {}).get("repository", ""),
                 skills=_skill_rows(p), hooks=_hook_rows(p.hooks), mcp=_mcp_rows(p.mcp),
                 tools=len(plugins.tool_names(p.id)), files=_files(p), path=str(p.path),
                 inputs=plugins.input_state(p, lang), servers=_server_states(p.id) if p.mcp else [])
        if p.id == "houdini":
            from houdini_agent.core import apps
            d["tools"] = len(apps.houdini_tool_names())
    elif entry is not None:
        d = _common(_card_entry(entry, lang), lang)
        man = entry.get("manifest") or {}
        pre = entry.get("preview") or {}
        root = Path(".")
        gh = _gh_parts(str(entry.get("source") or ""))
        skills = []
        for s in pre.get("skills") or []:
            url = ""
            if gh:
                sub = gh["sub"]
                rel = "SKILL.md" if len(pre["skills"]) == 1 and sub.endswith(s["name"]) else "skills/%s/SKILL.md" % s["name"]
                url = "https://github.com/%s/%s/blob/%s/%s" % (gh["owner"], gh["repo"], gh["ref"] or "HEAD",
                                                               "/".join(x for x in (sub, rel) if x))
            skills.append({"name": str(s.get("name") or ""), "description": str(s.get("description") or ""),
                           "path": "", "url": url})
        d.update(overview=_loc(entry, "overview", en), author=str(entry.get("publisher") or ""),
                 license=str(entry.get("license") or ""), homepage=str(entry.get("homepage") or ""),
                 repository=str(entry.get("repository") or ""), skills=skills,
                 mcp=_mcp_rows(plugins.parse_mcp(man.get("mcpServers") or pre.get("mcpServers") or {}, root)),
                 inputs=_input_rows_preview(man.get("inputs") or entry.get("inputs"), lang),
                 hooks=_hook_rows(plugins.parse_hooks(man.get("hooks") or pre.get("hooks") or {}, root)))
    else:
        return None
    d["runs_commands"] = bool(d["hooks"]) or any(m["transport"] == "stdio" for m in d["mcp"])
    d["network"] = any(m["transport"] != "stdio" for m in d["mcp"]) or not d["builtin"]
    return d


def staged_detail(st: Dict[str, Any], lang: str = "zh") -> dict:
    """暂存区里的插件（安装前审核）：同 detail 的结构，文件列表来自暂存目录。"""
    en = lang == "en"
    p: plugins.Plugin = st["plugin"]
    entry = catalog.get(p.install.get("catalog") or "")
    card = _card_installed(p, entry, lang)
    card.update(installed=False, enabled=False, trust="catalog" if entry else "local",
                source=str(p.install.get("source") or ""))
    d = _common(card, lang)
    d.update(overview=_loc(p, "overview", en) or plugins._readme(p.path), author=p.author, author_url=p.author_url,
             license=p.license, homepage=p.homepage, repository=p.repository, files=_files(p),
             skills=[{**r, "path": ""} for r in _skill_rows(p)],
             hooks=_hook_rows(p.hooks), mcp=_mcp_rows(p.mcp),
             inputs=plugins.input_state(p, lang))
    d["runs_commands"] = bool(d["hooks"]) or any(m["transport"] == "stdio" for m in d["mcp"])
    d["network"] = True
    return d


def read_file(pid: str, rel: str) -> Dict[str, Any]:
    """已安装插件目录里的文本文件（SKILL.md、清单、脚本）。"""
    p = plugins.get(pid)
    if p is None:
        return {"ok": False, "error": "插件未安装"}
    try:
        f = plugins._inside(p.path, install.safe_rel(rel))
    except (ValueError, install.InstallError) as e:
        return {"ok": False, "error": str(e)}
    if not f.is_file():
        return {"ok": False, "error": "文件不存在"}
    data = f.read_bytes()[:MAX_READ]
    if b"\0" in data[:4096]:
        return {"ok": False, "error": "二进制文件，不能预览"}
    return {"ok": True, "text": data.decode("utf-8", errors="replace")}
