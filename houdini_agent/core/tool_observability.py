# -*- coding: utf-8 -*-
"""工具调用观测（jsonl）：名字/成败/时长/错误类，本地落盘。

背景：这轮工具审计靠人工挖 session json 考古。每工具调用记一行本地
jsonl，审计时直接出统计——"失败率最高的工具"一目了然。

设计：
  - 记录点 = 工具执行的统一入口（app 侧 _tool_executor 分派处；
    bridge/Houdini 侧不重复记，避免双计）
  - 文件 = cache/telemetry/tool_calls.jsonl（shared.get_cache_dir）
  - 每行：ts, tool, ok, ms, err_class（错误首行归一化）, hip（可空）
  - 轮转：>5MB 时截断保留后半（简单防失控）
  - 失败静默：观测永不影响主流程
"""

import json
import os
import re
import threading
import time
from pathlib import Path

_MAX_BYTES = 5 * 1024 * 1024
_LOCK = threading.Lock()          # 同轮只读工具并行执行时多线程同时记录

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
    with _LOCK:
        _record(tool_name, ok, ms, error_text, hip)


def _record(tool_name, ok, ms, error_text, hip):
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


