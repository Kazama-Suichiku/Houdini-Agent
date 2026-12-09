# -*- coding: utf-8 -*-
"""实测插件目录里的 MCP 连接器，把结果写回 catalog.json 的 verify 字段。

    python tools/verify_mcp_catalog.py                 # 全部带 MCP 的目录项，只打印
    python tools/verify_mcp_catalog.py fetch git --write
    python tools/verify_mcp_catalog.py --candidates new.json --json out.json   # 还没进目录的候选条目（同目录项格式）

每个服务器真的启动 / 连接一次：initialize → tools/list。
- 不要 key 的：连上并列出工具 → verify.status = "connected"。
- 要 key 的：没有 key 时用占位值启动；能列出工具 → "needs_key"（工具数照记），调用要用户自己的 key。
  环境变量里有真 key（与 inputs 同名）时用真 key，连上就是 "connected"。
- 远程 OAuth 的：连接拿到 401 后跑一遍 OAuth 发现（受保护资源元数据 → 授权服务器元数据），再用客户端登录时
  先真的动态注册一次，再请求授权页确认没有当场拒绝；不支持动态注册或被拒、且授权服务器声明支持 CIMD 时，再用
  官网上的描述文件地址当 client_id（回调用登记的固定端口）测一次。走通 → "needs_account"（登录即用，要用户在
  浏览器登录才能测完），只有 CIMD 走通的 via = "cimd"，--write 时给这个服务器写上 oauth.client = "cimd"；
  再不行且服务器只收 https 回调时，用官网中转页地址动态注册一次，走通的 via = "relay"，写上 oauth.redirect = "https"；
  都不行 → "needs_approval"（服务方只接受预先审核过的客户端，界面默认不展示），reason 记原因：
  no_public_client（两种都不支持）、register_rejected、authorize_rejected（回调地址或 client_id 不在白名单）。
- 服务器在用户软件里的（地址是本机，比如 UE 编辑器的 http://127.0.0.1:8000/mcp）：连不上 → "needs_app"。
- 非机密的必填项（比如允许访问的目录）用临时目录填。
失败的不改 verify，只在输出里报错。首次运行 npx / uvx 要下载包，超时给得长。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import secrets
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# 只用干净的临时用户数据：不读本机已登录的连接器 token、插件 key，也不向社区账号要凭据
# （npx / uvx 的包缓存仍用原来的位置，否则每次都重新下载，uv 在空缓存目录下还会装包失败）
_SANDBOX = tempfile.mkdtemp(prefix="mcp-verify-data-")
_local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
os.environ.setdefault("UV_CACHE_DIR", os.path.join(_local, "uv", "cache"))
os.environ.setdefault("npm_config_cache", os.path.join(_local, "npm-cache"))
os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = _SANDBOX

from houdini_agent import plugins                                   # noqa: E402
from houdini_agent.core import mcp_oauth                             # noqa: E402
from houdini_agent.core.app_tools import mcp_external as mx          # noqa: E402

from houdini_agent.community import vault_sync                     # noqa: E402

vault_sync.active = lambda: False
CATALOG = ROOT / "houdini_agent" / "plugins" / "catalog.json"
PLACEHOLDER = "verify-placeholder-key"


def _servers(entry: dict):
    man = entry.get("manifest") or {}
    pre = entry.get("preview") or {}
    inputs = plugins.parse_inputs(man.get("inputs") or entry.get("inputs"))
    keep = tuple(i["key"] for i in inputs)
    servers = plugins.parse_mcp(man.get("mcpServers") or pre.get("mcpServers") or entry.get("mcpServers") or {},
                                Path(tempfile.gettempdir()), keep)
    return inputs, servers


# 服务器启动 / 连接时拿占位 key 去服务方校验并被拒：说明服务器能跑、能连到服务方，只差用户的真 key
_KEY_REJECTED = re.compile(r"invalid_auth|authentication failed|unauthori[sz]ed|invalid (api )?(key|token)|"
                           r"authorization header|HTTP 40[13]", re.I)


def _all_errors(s) -> str:
    tail = getattr(getattr(s, "transport", None), "stderr_tail", None)
    return (s.last_error or "") + " | " + (tail() if callable(tail) else "")


def _local_url(cfg: dict) -> bool:
    from urllib.parse import urlparse
    return bool(cfg.get("url")) and urlparse(str(cfg["url"])).hostname in ("127.0.0.1", "localhost", "::1")


REDIRECT = "http://127.0.0.1:53682/callback"
CIMD_REDIRECT = mcp_oauth.client_metadata()["redirect_uris"][0]
HINTS = {"cimd": {"client": "cimd"}, "relay": {"redirect": "https"}}


def _protected_resource(url: str):
    for u in mcp_oauth._wellknown(url, "oauth-protected-resource"):
        d = mcp_oauth._get_json(u)
        if d and d.get("authorization_servers"):
            return d
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _try_client(meta: dict, oauth_cfg: dict) -> dict:
    """配置里有服务方公开的 client_id 就只测它；否则先动态注册，不行再 CIMD，再不行用 https 中转回调动态注册。"""
    if oauth_cfg.get("client_id"):
        return _try_one(meta, "fixed", str(oauth_cfg["client_id"]))
    res = _try_one(meta, "dcr") if meta.get("registration_endpoint") else None
    if (res is None or not res["client_ok"]) and meta.get("cimd"):
        res = _try_one(meta, "cimd")
    if res is not None and not res["client_ok"] and meta.get("registration_endpoint"):
        relay = _try_one(meta, "relay")
        res = relay if relay["client_ok"] else res
    return res or {"client_ok": False, "reason": "no_public_client", "client_error": "既不支持 CIMD 也不支持动态注册"}


def _try_one(meta: dict, via: str, client_id: str = "") -> dict:
    """用一种客户端身份打开授权页（不跟随跳转）：注册失败或授权页 4xx 说明要服务方审批。"""
    if via == "cimd":
        client, redirect = {"client_id": mcp_oauth.CLIENT_METADATA_URL}, CIMD_REDIRECT
    elif via == "fixed":
        client, redirect = {"client_id": client_id}, REDIRECT
    else:
        redirect = mcp_oauth.RELAY_REDIRECT if via == "relay" else REDIRECT
        try:
            client = mcp_oauth._register(meta, redirect)
        except Exception as e:
            return {"client_ok": False, "via": via, "reason": "register_rejected", "client_error": str(e)[:300]}
    q = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect,
         "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "code_challenge_method": "S256",
         "state": "%d.%s" % (mcp_oauth.CIMD_PORTS[0], secrets.token_urlsafe(24)), "resource": meta["resource"]}
    if meta.get("scopes"):
        q["scope"] = meta["scopes"]
    ep = meta["authorization_endpoint"]
    req = urllib.request.Request(ep + ("&" if "?" in ep else "?") + urllib.parse.urlencode(q),
                                 headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131",
                                          "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    try:
        code = urllib.request.build_opener(_NoRedirect).open(req, timeout=20).status
    except urllib.error.HTTPError as e:
        code = e.code
        loc = e.headers.get("Location") or ""
        if 300 <= code < 400 and "error=" in loc and loc.startswith(redirect):
            return {"client_ok": False, "via": via, "reason": "authorize_rejected",
                    "client_error": "授权页拒绝: " + loc[len(redirect):][:200]}
    except Exception as e:
        return {"client_ok": True, "via": via, "authorize": "unreachable: %s" % str(e)[:80]}
    if 400 <= code < 500 and code not in (401, 403, 406, 429):
        return {"client_ok": False, "via": via, "reason": "authorize_rejected", "client_error": "授权页 HTTP %d" % code}
    return {"client_ok": True, "via": via, "authorize": code}


def verify_entry(entry: dict, timeout: float, scratch: Path) -> dict:
    inputs, servers = _servers(entry)
    vals, placeholder = {}, False
    for i in inputs:
        v = os.environ.get(i["key"], "") or i["default"]
        if not v and i["required"]:
            if i["secret"]:
                v, placeholder = PLACEHOLDER, True
            else:
                d = scratch / entry["id"]
                d.mkdir(parents=True, exist_ok=True)
                v = str(d)
        vals[i["key"]] = v
    out = {"id": entry["id"], "servers": [], "status": "", "tools": 0, "error": "", "reason": "", "via": ""}
    for name, cfg in servers.items():
        cfg = plugins._fill(cfg, vals) if inputs else cfg
        s = mx.Server(name, cfg)
        ok = s.ensure(timeout=timeout)
        row = {"name": name, "status": s.status, "tools": len(s.tools) if ok else 0,
               "tool_names": [t["name"] for t in s.tools][:40] if ok else [], "error": s.last_error[:600],
               "key_rejected": bool(placeholder and _KEY_REJECTED.search(_all_errors(s))),
               "server": (s.server_info or {}).get("name", "")}
        prm = _protected_resource(str(cfg["url"])) if s.status == "已连接" and cfg.get("url") else None
        if prm:
            # 不登录也能列工具，但公布了受保护资源元数据：调用要账号（比如 Google Drive），按 OAuth 的检查
            try:
                meta = mcp_oauth.discover(str(cfg["url"]), "")
                row["oauth"] = {"issuer": meta["issuer"], "dcr": bool(meta["registration_endpoint"]),
                                "scopes": meta["scopes"], "listed_without_login": True}
                row["oauth"].update(_try_client(meta, cfg.get("oauth") if isinstance(cfg.get("oauth"), dict) else {}))
            except Exception as e:
                row["oauth_error"] = str(e)[:300]
        if s.status == "需要登录" and cfg.get("url"):
            try:
                meta = mcp_oauth.discover(str(cfg["url"]), s.auth_www)
                row["oauth"] = {"issuer": meta["issuer"], "dcr": bool(meta["registration_endpoint"]),
                                "scopes": meta["scopes"]}
                row["oauth"].update(_try_client(meta, cfg.get("oauth") if isinstance(cfg.get("oauth"), dict) else {}))
            except Exception as e:
                row["oauth_error"] = str(e)[:300]
        s.close()
        out["servers"].append(row)
    rows = out["servers"]
    if rows and all(r["status"] == "已连接" for r in rows) and not any(r.get("oauth") or r.get("oauth_error") for r in rows):
        out["status"] = "needs_key" if placeholder else "connected"
        out["tools"] = sum(r["tools"] for r in rows)
    elif placeholder and rows and all(r["status"] in ("已连接", "需要登录") or r["key_rejected"]
                                      for r in rows):
        # 远程服务器认出了占位 key 并拒绝（401）：服务器在线，要用户自己的 key 才能测完
        out["status"] = "needs_key"
        out["tools"] = sum(r["tools"] for r in rows)
    elif rows and all(r["status"] in ("已连接", "需要登录") for r in rows) and any(r.get("oauth") for r in rows):
        auth = [r["oauth"] for r in rows if r.get("oauth")]
        out["status"] = "needs_account" if all(a.get("client_ok") for a in auth) else "needs_approval"
        out["tools"] = sum(r["tools"] for r in rows)
        out["error"] = "; ".join(a.get("client_error") or "" for a in auth if not a.get("client_ok"))
        out["reason"] = next((a["reason"] for a in auth if not a.get("client_ok")), "")
        out["via"] = next((a["via"] for a in auth if a.get("client_ok") and a.get("via") in HINTS), "")
    elif rows and all(r["status"] in ("已连接", "需要登录") for r in rows) and any(r.get("oauth_error") for r in rows):
        out["error"] = "; ".join("%s: OAuth 发现失败 %s" % (r["name"], r.get("oauth_error")) for r in rows if r.get("oauth_error"))
    elif rows and all(r["status"] == "已连接" or _local_url(servers[r["name"]]) for r in rows):
        # 服务器在用户的软件里（UE 编辑器、Figma 桌面版…）：软件没开就连不上，要用户打开后才能测完
        out["status"] = "needs_app"
        out["error"] = "; ".join("%s: %s" % (r["name"], r["error"] or r["status"]) for r in rows if r["status"] != "已连接")
    else:
        out["error"] = "; ".join("%s: %s" % (r["name"], r["error"] or r["status"]) for r in rows
                                 if r["status"] != "已连接") or "没有 MCP 服务器"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--write", action="store_true", help="把结果写回 catalog.json")
    ap.add_argument("--timeout", type=float, default=240.0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json", help="把完整结果另存到这个文件")
    ap.add_argument("--candidates", help="验证这个文件里的候选条目（JSON 数组，同目录项格式），不碰 catalog.json")
    a = ap.parse_args()

    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    pool_entries = json.loads(Path(a.candidates).read_text(encoding="utf-8")) if a.candidates else cat["plugins"]
    if a.candidates and a.write:
        ap.error("--candidates 不能和 --write 一起用")
    entries = [e for e in pool_entries if (not a.ids or e["id"] in a.ids) and _servers(e)[1]]
    scratch = Path(tempfile.mkdtemp(prefix="mcp-verify-"))
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        results = list(pool.map(lambda e: verify_entry(e, a.timeout, scratch), entries))

    today = datetime.date.today().isoformat()
    by_id = {r["id"]: r for r in results}
    for r in results:
        mark = r["status"] or "FAIL"
        print("%-28s %-14s tools=%-3d %s" % (r["id"], mark, r["tools"], r["error"][:160]))
        for s in r["servers"]:
            extra = (" oauth=%s" % s["oauth"]) if s.get("oauth") else ""
            print("    - %-22s %s %s%s" % (s["name"], s["status"], ",".join(s["tool_names"][:12]), extra))
    if a.json:
        Path(a.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.write:
        for e in cat["plugins"]:
            r = by_id.get(e["id"])
            if r and r["status"]:
                v = dict(e.get("verify") or {})
                v.update(status=r["status"], date=today, tools=r["tools"])
                v.pop("reason", None)
                if r["reason"]:
                    v["reason"] = r["reason"]
                for name, srv in (e.get("manifest") or {}).get("mcpServers", {}).items():
                    if srv.get("oauth") is False:
                        continue
                    o = srv.get("oauth") if isinstance(srv.get("oauth"), dict) else {}
                    o.pop("client", None)
                    o.pop("redirect", None)
                    a = next((s.get("oauth") or {} for s in r["servers"] if s["name"] == name), {})
                    if a.get("client_ok") and a.get("via") in HINTS:
                        o.update(HINTS[a["via"]])
                    if o:
                        srv["oauth"] = o
                    else:
                        srv.pop("oauth", None)
                e["verify"] = v
        CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已写回", CATALOG)
    mx.shutdown()
    return 0 if all(r["status"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
