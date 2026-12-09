# -*- coding: utf-8 -*-
"""实测插件目录里的 MCP 连接器，把结果写回 catalog.json 的 verify 字段。

    python tools/verify_mcp_catalog.py                 # 全部带 MCP 的目录项，只打印
    python tools/verify_mcp_catalog.py fetch git --write

每个服务器真的启动 / 连接一次：initialize → tools/list。
- 不要 key 的：连上并列出工具 → verify.status = "connected"。
- 要 key 的：没有 key 时用占位值启动；能列出工具 → "needs_key"（工具数照记），调用要用户自己的 key。
  环境变量里有真 key（与 inputs 同名）时用真 key，连上就是 "connected"。
- 远程 OAuth 的：连接拿到 401 后跑一遍 OAuth 发现（受保护资源元数据 → 授权服务器元数据 → 有没有动态注册），
  走通 → "needs_account"（要用户在浏览器登录才能测完）。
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
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from houdini_agent import plugins                                   # noqa: E402
from houdini_agent.core import mcp_oauth                             # noqa: E402
from houdini_agent.core.app_tools import mcp_external as mx          # noqa: E402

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
    out = {"id": entry["id"], "servers": [], "status": "", "tools": 0, "error": ""}
    for name, cfg in servers.items():
        cfg = plugins._fill(cfg, vals) if inputs else cfg
        s = mx.Server(name, cfg)
        ok = s.ensure(timeout=timeout)
        row = {"name": name, "status": s.status, "tools": len(s.tools) if ok else 0,
               "tool_names": [t["name"] for t in s.tools][:40] if ok else [], "error": s.last_error[:600],
               "key_rejected": bool(placeholder and _KEY_REJECTED.search(_all_errors(s))),
               "server": (s.server_info or {}).get("name", "")}
        if s.status == "需要登录" and cfg.get("url"):
            try:
                meta = mcp_oauth.discover(str(cfg["url"]), s.auth_www)
                row["oauth"] = {"issuer": meta["issuer"], "dcr": bool(meta["registration_endpoint"]),
                                "scopes": meta["scopes"]}
            except Exception as e:
                row["oauth_error"] = str(e)
        s.close()
        out["servers"].append(row)
    rows = out["servers"]
    if rows and all(r["status"] == "已连接" for r in rows):
        out["status"] = "needs_key" if placeholder else "connected"
        out["tools"] = sum(r["tools"] for r in rows)
    elif placeholder and rows and all(r["status"] in ("已连接", "需要登录") or r["key_rejected"]
                                      for r in rows):
        # 远程服务器认出了占位 key 并拒绝（401）：服务器在线，要用户自己的 key 才能测完
        out["status"] = "needs_key"
        out["tools"] = sum(r["tools"] for r in rows)
    elif rows and all(r["status"] in ("已连接", "需要登录") for r in rows) and any(r.get("oauth") for r in rows):
        out["status"] = "needs_account"
        out["tools"] = sum(r["tools"] for r in rows)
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
    a = ap.parse_args()

    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    entries = [e for e in cat["plugins"] if (not a.ids or e["id"] in a.ids) and _servers(e)[1]]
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
                e["verify"] = v
        CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已写回", CATALOG)
    mx.shutdown()
    return 0 if all(r["status"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
