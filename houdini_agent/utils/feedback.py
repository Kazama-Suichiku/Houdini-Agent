# -*- coding: utf-8 -*-
"""「发送反馈」：把用户的描述、诊断信息、最近日志和（可选）当前会话记录打成一份报告，
POST 到 houdini-agent.com/api/feedback。发送失败时存到本机诊断目录，不丢。"""

from __future__ import annotations

import json
import os
import platform
import time
import urllib.request
import uuid

from houdini_agent.utils import diagnostics

DEFAULT_URL = "https://houdini-agent.com/api/feedback"
MAX_BYTES = 3_800_000           # 服务器上限 4 MB，留一点余量
TIMEOUT = 20


def feedback_url() -> str:
    env = os.environ.get("HAGENT_FEEDBACK_URL")
    if env:
        return env
    try:
        from houdini_agent.meshy import telemetry
        u = telemetry.telemetry_url()
        if u and u.rstrip("/").endswith("/api/telemetry"):
            return u.rstrip("/")[: -len("/telemetry")] + "/feedback"
    except Exception:
        pass
    return DEFAULT_URL


def _clean_content(c):
    """会话消息里的图片（base64）换成占位，其余原样。"""
    if isinstance(c, list):
        out = []
        for part in c:
            if isinstance(part, dict) and part.get("type") in ("image", "image_url", "input_image"):
                out.append({"type": part.get("type"), "omitted": "image"})
            else:
                out.append(_clean_content(part))
        return out
    if isinstance(c, dict):
        return {k: ("[image omitted]" if k in ("data", "image_url") and isinstance(v, (str, dict)) and len(str(v)) > 2000
                    else _clean_content(v)) for k, v in c.items()}
    return c


def recent_dumps(folder, max_age=86400, limit=2):
    """最近一天里最新的卡顿记录 / 线程现场（freeze_*.txt、threads_*.txt），随反馈一起发，不用用户自己找文件。"""
    now = time.time()
    try:
        files = [p for p in folder.glob("*.txt") if p.name.startswith(("freeze_", "threads_"))
                 and now - p.stat().st_mtime <= max_age]
    except OSError:
        return {}
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return {p.name: diagnostics.tail(p, 400) for p in files[:limit]}


def build_report(text, diagnostics_text="", logs=None, transcript=None, install_id="", version=""):
    report = {
        "id": uuid.uuid4().hex,
        "ts": int(time.time()),
        "text": str(text or "").strip(),
        "install_id": install_id,
        "version": version,
        "os": platform.platform(),
        "diagnostics": diagnostics_text,
        "logs": dict(logs or {}),
        "transcript": None,
    }
    if transcript:
        msgs = [_clean_content(m) for m in transcript]
        # 太大时从最早的消息开始丢，保留最近的部分
        while msgs:
            report["transcript"] = msgs
            if len(json.dumps(report, ensure_ascii=False).encode("utf-8")) <= MAX_BYTES:
                break
            msgs = msgs[max(1, len(msgs) // 5):]
            report["transcript_truncated"] = True
        else:
            report["transcript"] = None
    while len(json.dumps(report, ensure_ascii=False).encode("utf-8")) > MAX_BYTES and report["logs"]:
        report["logs"].pop(next(iter(report["logs"])))
    return report


def send(report, url=None):
    """返回 (ok, 说明)。"""
    body = json.dumps(report, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url or feedback_url(), data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "HoudiniAgent"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8") or "{}")
        return bool(data.get("ok")), str(data.get("id") or data.get("error") or "")
    except Exception as e:
        code = getattr(e, "code", None)
        return False, ("HTTP %s" % code) if code else str(e)


def save_local(report):
    p = diagnostics.diag_dir() / ("feedback_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
    p.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return p
