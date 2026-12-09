# -*- coding: utf-8 -*-
"""官方 MCP Registry（registry.modelcontextprotocol.io）的长尾连接器：按需在线搜索 / 翻页。

Registry 有近 9 万个服务器，大半是批量生成的，不打包进程序：插件页的“未验证”分区和 agent 的 search_plugins
直接查 Registry API，结果转成目录条目格式。这些条目没有经过连接测试，界面标“未验证”，只在自己的分区和搜索里出现。

只收能直接运行的：远程 streamable-http / sse（地址里没有模板变量），或 npm（npx）/ PyPI（uvx）的 stdio 包，
且没有必填的命令行参数；没有说明的不收；同一个发布者（命名空间）一页里最多 3 个，免得批量发布的刷屏；
和精选目录（catalog.json）重复的（同一个仓库、包或地址）不收。环境变量和远程请求头转成安装时让用户填的 inputs。
见过的条目存在 <用户数据>/plugin_registry.json，详情页和安装按 id 取。
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

from houdini_agent.plugins import icon_cache
from houdini_agent.utils.app_dirs import data_path

API = "https://registry.modelcontextprotocol.io/v0.1/servers"
PAGE = 100
PER_PUBLISHER = 3
MAX_PAGES = 6            # 一次搜索最多翻几页 API
SEEN_MAX = 3000
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_lock = threading.Lock()
_seen: Dict[str, dict] = {}
_loaded = [False]
# 浏览（空查询）时按 API 顺序累积的条目和下一页游标；查询结果缓存几分钟
_browse: Dict[str, object] = {"rows": [], "cursor": "", "done": False}
_queries: Dict[str, Tuple[float, List[dict], bool]] = {}
QUERY_TTL = 300


def _ua() -> str:
    from houdini_agent.core import mcp_oauth
    return mcp_oauth.user_agent()


def seen_file():
    return data_path("plugin_registry.json")


def _load_seen() -> None:
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        data = json.loads(seen_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            _seen.update({k: v for k, v in data.items() if isinstance(v, dict)})
    except Exception:
        pass


def _remember(rows: List[dict]) -> None:
    with _lock:
        _load_seen()
        for e in rows:
            _seen.pop(e["id"], None)
            _seen[e["id"]] = e
        while len(_seen) > SEEN_MAX:
            _seen.pop(next(iter(_seen)))
        snap = dict(_seen)
    try:
        f = seen_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("[plugins] 保存 Registry 缓存失败:", e)


def get(cid: str) -> Optional[dict]:
    with _lock:
        _load_seen()
        return _seen.get(cid)


# ─────────────────────────── 转换 ───────────────────────────

def _slug(s: str, n: int) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")[:n].strip("-")


def _publisher(name: str) -> str:
    parts = name.split("/")[0].split(".")
    if len(parts) >= 3 and parts[0] == "io" and parts[1] == "github":
        return parts[2]
    return ".".join(reversed(parts)) if len(parts) > 1 else parts[0]


def _input(name: str, x: dict) -> dict:
    return {"key": name, "label": name, "description": str(x.get("description") or "")[:300],
            "secret": bool(x.get("isSecret")), "required": bool(x.get("isRequired")),
            "default": str(x.get("default") or "")}


def _remote(v: dict):
    for kind in ("streamable-http", "sse"):
        for r in v.get("remotes") or []:
            url = str(r.get("url") or "")
            if r.get("type") != kind or not url.startswith("https://") or "{" in url:
                continue
            cfg: dict = {"type": "http" if kind == "streamable-http" else "sse", "url": url}
            inputs, headers = [], {}
            for h in r.get("headers") or []:
                hn = str(h.get("name") or "")
                key = re.sub(r"[^A-Za-z0-9_]", "_", hn).upper()
                if not hn or not KEY.match(key):
                    continue
                val = str(h.get("value") or "")
                if "{" in val:              # "Bearer {token}" → "Bearer ${KEY}"
                    val = re.sub(r"\{[^}]*\}", "${%s}" % key, val)
                elif not val:
                    val = "${%s}" % key
                else:
                    continue
                headers[hn] = val
                inputs.append(_input(key, h))
            if headers:
                cfg["headers"] = headers
            return cfg, inputs, url.lower().rstrip("/")
    return None


def _package(v: dict):
    for p in v.get("packages") or []:
        rt, ident, ver = p.get("registryType"), str(p.get("identifier") or ""), str(p.get("version") or "")
        if (p.get("transport") or {}).get("type") != "stdio" or not ident or rt not in ("npm", "pypi"):
            continue
        args_all = (p.get("packageArguments") or []) + (p.get("runtimeArguments") or [])
        if any(a.get("isRequired") and not (a.get("value") or a.get("default")) for a in args_all):
            continue
        spec = "%s@%s" % (ident, ver) if ver else ident
        cfg: dict = {"command": "npx", "args": ["-y", spec]} if rt == "npm" else {"command": "uvx", "args": [spec]}
        for a in p.get("packageArguments") or []:
            val = str(a.get("value") or a.get("default") or "")
            if not val:
                continue
            if a.get("type") == "named" and a.get("name"):
                cfg["args"] += [str(a["name"]), val]
            elif a.get("type") == "positional":
                cfg["args"].append(val)
        inputs, env = [], {}
        for e in p.get("environmentVariables") or []:
            n = str(e.get("name") or "")
            if KEY.match(n):
                env[n] = "${%s}" % n
                inputs.append(_input(n, e))
        if env:
            cfg["env"] = env
        return cfg, inputs, "pkg:" + ident.lower()
    return None


def _curated_keys() -> set:
    from houdini_agent.plugins import catalog
    keys = set()
    for e in catalog.entries():
        for k in ("repository", "source"):
            if e.get(k):
                keys.add(str(e[k]).lower().rstrip("/").replace("github:", "https://github.com/"))
        for cfg in ((e.get("manifest") or {}).get("mcpServers") or e.get("mcpServers") or {}).values():
            if cfg.get("url"):
                keys.add(str(cfg["url"]).lower().rstrip("/"))
            for a in cfg.get("args") or []:
                if isinstance(a, str) and a and a[0] not in "-$":
                    keys.add("pkg:" + (a.rsplit("@", 1)[0] if a.count("@") > (1 if a.startswith("@") else 0) else a).lower())
    return keys


def convert(item: dict, curated: set) -> Optional[dict]:
    """Registry 的一条 → 目录条目；不能直接运行 / 没说明 / 和精选目录重复的返回 None。"""
    v = item.get("server") or {}
    meta = (item.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
    name, desc = str(v.get("name") or ""), str(v.get("description") or "").strip()
    if meta.get("status", "active") != "active" or not name or len(desc) < 12:
        return None
    got = _remote(v) or _package(v)
    if got is None:
        return None
    cfg, inputs, key = got
    repo = str((v.get("repository") or {}).get("url") or "")
    if {key, repo.lower().rstrip("/")} & curated:
        return None
    title = str(v.get("title") or name.split("/")[-1])
    icons = icon_cache.candidates(v.get("icons"), repo, str(v.get("websiteUrl") or ""))
    e = {"id": "reg-" + _slug(name, 56), "name": title, "name_en": title, "description": desc[:240],
         "description_en": desc[:240], "publisher": _publisher(name), "repository": repo,
         "homepage": str(v.get("websiteUrl") or ""), "version": str(v.get("version") or ""), "registry": name,
         "categories": [], "icon": icons[0] if icons else "", "icon_alts": icons[1:], "manifest": {"mcpServers": {_slug(name.split("/")[-1], 24) or "server": cfg}}}
    if inputs:
        e["manifest"]["inputs"] = inputs
    return {k: x for k, x in e.items() if x not in ("", None, [])}


# ─────────────────────────── 查询 ───────────────────────────

def _page(cursor: str, search: str) -> Tuple[List[dict], str]:
    q = {"version": "latest", "limit": str(PAGE)}
    if cursor:
        q["cursor"] = cursor
    if search:
        q["search"] = search
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q), headers={"User-Agent": _ua()})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    return list(data.get("servers") or []), str((data.get("metadata") or {}).get("nextCursor") or "")


def _accept(raw: List[dict], curated: set, per_pub: Dict[str, int], out: List[dict], ids: set) -> None:
    for item in raw:
        e = convert(item, curated)
        if e is None or e["id"] in ids:
            continue
        ns = e["registry"].split("/")[0]
        if per_pub.get(ns, 0) >= PER_PUBLISHER:
            continue
        per_pub[ns] = per_pub.get(ns, 0) + 1
        ids.add(e["id"])
        out.append(e)


def search(query: str, limit: int = 30, offset: int = 0) -> Tuple[List[dict], bool]:
    """返回 (这一页, 后面还有没有)。空查询按 Registry 的顺序浏览；有查询时用 Registry 的名字搜索，
    再按说明 / 发布者里出现的关键词排序。网络错误抛 OSError / ValueError。"""
    q = " ".join(str(query or "").lower().split())
    curated = _curated_keys()
    if not q:
        with _lock:
            rows: List[dict] = list(_browse["rows"])          # type: ignore[arg-type]
            cursor, done = str(_browse["cursor"]), bool(_browse["done"])
        per_pub: Dict[str, int] = {}
        for e in rows:
            ns = e["registry"].split("/")[0]
            per_pub[ns] = per_pub.get(ns, 0) + 1
        ids = {e["id"] for e in rows}
        pages = 0
        while len(rows) < offset + limit + 1 and not done and pages < MAX_PAGES * 3:
            raw, cursor = _page(cursor, "")
            pages += 1
            _accept(raw, curated, per_pub, rows, ids)
            done = not cursor
        with _lock:
            _browse.update(rows=rows, cursor=cursor, done=done)
        out = rows[offset:offset + limit]
        _remember(out)
        return out, len(rows) > offset + limit or not done
    hit = _queries.get(q)
    if hit and time.time() - hit[0] < QUERY_TTL and (len(hit[1]) >= offset + limit or not hit[2]):
        rows, more = hit[1], hit[2]
    else:
        # Registry 只按名字子串搜：用最长的那个词去搜，其余词在本地过滤
        toks = q.split()
        word = max(toks, key=len)
        rows, ids, per_pub, cursor, more = [], set(), {}, "", True
        for _ in range(MAX_PAGES):
            raw, cursor = _page(cursor, word)
            _accept(raw, curated, per_pub, rows, ids)
            more = bool(cursor)
            if not more or len(rows) >= offset + limit + 20:
                break
        hay = lambda e: " ".join(str(e.get(k) or "") for k in ("id", "name", "description", "publisher", "registry")).lower()
        rows = [e for e in rows if all(t in hay(e) for t in toks)]
        rows.sort(key=lambda e: (-sum(t in (e["id"] + " " + e["name"]).lower() for t in toks), e["name"].lower()))
        _queries[q] = (time.time(), rows, more)
    out = rows[offset:offset + limit]
    _remember(out)
    return out, len(rows) > offset + limit or more
