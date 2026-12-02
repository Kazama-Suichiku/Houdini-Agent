# -*- coding: utf-8 -*-
"""Agent 运行事件日志，供事后排查。

- %LOCALAPPDATA%/HoudiniAgent/agent_events.log：每行一个 JSON 事件（压缩、请求出错、清洗时丢弃了工具配对…）
- %LOCALAPPDATA%/HoudiniAgent/debug_requests/：出错那一刻发出的请求快照（图片已去掉），只保留最近 MAX_DUMPS 份

都只写在本机，不上传。
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

MAX_DUMPS = 20
_LOCK = threading.Lock()


def _base() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HoudiniAgent"


def log_event(kind: str, **fields: Any) -> None:
    """追加一条事件。失败静默：日志绝不能影响对话本身。"""
    try:
        rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind}
        rec.update(fields)
        p = _base() / "agent_events.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(rec, ensure_ascii=False, default=str)
        with _LOCK, p.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _strip_images(content: Any) -> Any:
    if not isinstance(content, list):
        return content
    out = []
    for part in content:
        if isinstance(part, dict) and part.get("type") in ("image_url", "image"):
            out.append({"type": part.get("type"), "omitted": True})
        else:
            out.append(part)
    return out


def dump_request(messages: list, tools: Optional[list] = None, **meta: Any) -> str:
    """把一次请求的消息列表存成 JSON（图片替换为占位），返回文件路径；失败返回空串。"""
    try:
        d = _base() / "debug_requests"
        d.mkdir(parents=True, exist_ok=True)
        msgs = []
        for m in messages or []:
            mm = dict(m)
            mm["content"] = _strip_images(mm.get("content"))
            mm.pop("_anthropic_thinking_blocks", None)
            msgs.append(mm)
        now = time.time()
        name = "%s_%03d_%s.json" % (time.strftime("%Y%m%d_%H%M%S", time.localtime(now)), int(now * 1000) % 1000,
                                    str(meta.get("kind") or "request"))
        p = d / name
        data = {"meta": meta, "tool_names": [(t.get("function") or {}).get("name") for t in tools or []],
                "message_count": len(msgs), "messages": msgs}
        with _LOCK:
            p.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            files = sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime)
            for old in files[:-MAX_DUMPS]:
                try:
                    old.unlink()
                except OSError:
                    pass
        return str(p)
    except Exception:
        return ""
