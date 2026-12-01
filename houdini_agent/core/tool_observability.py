# -*- coding: utf-8 -*-
"""工具调用观测（jsonl）：名字/成败/时长/错误类，本地落盘。

背景：这轮工具审计靠人工挖 session json 考古。每工具调用记一行本地
jsonl，审计时直接出统计——"失败率最高的工具"一目了然。

设计：
  - 记录点 = 工具执行的统一入口（app 侧 _tool_executor 分派处 + 主线程
    _on_tool_exec_main；bridge/Houdini 侧不重复记，避免双计）
  - 文件 = cache/telemetry/tool_calls.jsonl（shared.get_cache_dir）
  - 每行：ts, tool, ok, ms, err_class（错误首行归一化）, hip（可空）
  - 轮转：>5MB 时截断保留后半（简单防失控）
  - 失败静默：观测永不影响主流程
"""

import json
import os
import re
import time
from pathlib import Path

_MAX_BYTES = 5 * 1024 * 1024

_REDACT_KEYS = ("api_key", "apikey", "token", "secret", "password")


def _log_path() -> Path:
    try:
        from shared.common_utils import get_cache_dir
        root = Path(get_cache_dir())
    except Exception:
        root = Path(__file__).resolve().parents[2] / "cache"
    d = root / "telemetry"
    d.mkdir(parents=True, exist_ok=True)
    return d / "tool_calls.jsonl"


def err_class(error_text) -> str:
    """错误文本 → 归一化错误类别（首行截断，去路径/参数细节）。"""
    if not error_text:
        return ""
    first = str(error_text).strip().splitlines()[0]
    first = re.sub(r'(["\']).*?\1', "'...'", first)[:120]
    return first


def record(tool_name: str, ok: bool, ms: float, error_text: str = "",
           hip: str = "") -> None:
    try:
        p = _log_path()
        try:
            if p.exists() and p.stat().st_size > _MAX_BYTES:
                text = p.read_text(encoding="utf-8", errors="replace")
                keep = text[len(text) // 2:]
                p.write_text(keep, encoding="utf-8")
        except Exception:
            pass
        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": str(tool_name or ""),
            "ok": bool(ok),
            "ms": round(float(ms or 0.0), 1),
            "err": err_class(error_text) if not ok else "",
            "hip": os.path.basename(str(hip or "")),
        }
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def summarize(lines: int = 0) -> dict:
    """统计最近 N 行（0=全部）：每工具调用数/失败数/平均时长，按失败率排序。"""
    try:
        p = _log_path()
        if not p.exists():
            return {"tools": {}, "total": 0}
        rows = p.read_text(encoding="utf-8", errors="replace").splitlines()
        if lines > 0:
            rows = rows[-lines:]
        tools = {}
        total = 0
        for line in rows:
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("tool") or "?"
            d = tools.setdefault(t, {"calls": 0, "fails": 0, "ms": 0.0})
            d["calls"] += 1
            if not r.get("ok"):
                d["fails"] += 1
                if r.get("err"):
                    d["last_err"] = r["err"]
            d["ms"] += float(r.get("ms") or 0.0)
            total += 1
        for d in tools.values():
            d["avg_ms"] = round(d["ms"] / d["calls"], 1) if d["calls"] else 0.0
            del d["ms"]
            d["fail_rate"] = round(d["fails"] / d["calls"], 3) if d["calls"] else 0.0
        # 失败率降序，其次调用量降序
        ordered = dict(sorted(tools.items(),
                              key=lambda kv: (-kv[1]["fail_rate"], -kv[1]["calls"])))
        return {"tools": ordered, "total": total}
    except Exception:
        return {"tools": {}, "total": 0}
