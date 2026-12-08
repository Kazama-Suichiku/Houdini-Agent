# -*- coding: utf-8 -*-
"""读 UE 工程日志（<工程>/Saved/Logs/<工程名>.log）。在 App 这边直接读文件：UE 卡住、崩溃之后也能读。

UE 日志一行一条：[2026.12.08-06.01.53:123][  0]LogBlueprint: Warning: 文字
没有 [时间] 前缀的行（调用栈、多行消息）算上一条的续行。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

_HEAD = re.compile(r"^\[(\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}:\d{3})\]\[\s*\d+\]([A-Za-z0-9_]+): (?:(Fatal|Error|Warning|Display|Log|Verbose|VeryVerbose): )?")
_LEVELS = {"fatal": 0, "error": 1, "warning": 2, "display": 3, "log": 4, "verbose": 5, "veryverbose": 6}
MAX_LINES = 1000
_OFFSETS: Dict[str, int] = {}       # 日志文件 → 上次读到的位置（mode=new 从这里接着读）


def log_path(project: str) -> Path:
    p = Path(project)
    return p.parent / "Saved" / "Logs" / ("%s.log" % p.stem)


def _entries(text: str) -> List[dict]:
    out: List[dict] = []
    for line in text.splitlines():
        m = _HEAD.match(line)
        if m:
            out.append({"time": m.group(1), "category": m.group(2), "level": (m.group(3) or "Log"),
                        "text": line[m.end():]})
        elif out:
            out[-1]["text"] += "\n" + line
        elif line.strip():     # 文件开头的无前缀行（引擎版本、命令行）
            out.append({"time": "", "category": "", "level": "Log", "text": line})
    return out


def read(project: str, mode: str = "new", level: str = "all", categories: Optional[List[str]] = None,
         pattern: str = "", exclude: str = "", limit: int = 200) -> dict:
    path = log_path(project)
    if not path.is_file():
        return {"success": False, "error": "没有找到工程日志 %s（编辑器还没启动过这个工程？）" % path}
    try:
        inc = re.compile(pattern, re.I) if pattern else None
        exc = re.compile(exclude, re.I) if exclude else None
    except re.error as e:
        return {"success": False, "error": "正则写错了：%s" % e}
    lvl = str(level or "all").lower()
    if lvl not in ("all",) + tuple(_LEVELS):
        return {"success": False, "error": "level 只能是 all / error / warning / display / log / verbose"}
    limit = max(1, min(int(limit or 200), MAX_LINES))
    cats = {c.lower() for c in (categories or []) if str(c).strip()}
    key = str(path).lower()
    size = path.stat().st_size
    start = 0
    mode = str(mode or "new").lower()
    if mode == "new":
        start = _OFFSETS.get(key, 0)
        if start > size:            # 编辑器重启后日志重新开始写
            start = 0
    elif mode != "all":
        return {"success": False, "error": "mode 只能是 new（上次读之后的新内容，第一次读是整份）或 all（整份，从编辑器启动开始）"}
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read()
    # 只读到最后一个完整的行，没写完的下次再读
    cut = data.rfind(b"\n") + 1
    data = data[:cut]
    _OFFSETS[key] = start + len(data)
    entries = _entries(data.decode("utf-8", "replace"))
    counts = {"error": 0, "warning": 0}
    picked = []
    for e in entries:
        lv = e["level"].lower()
        if lv in ("error", "fatal"):
            counts["error"] += 1
        elif lv == "warning":
            counts["warning"] += 1
        if lvl != "all" and _LEVELS.get(lv, 4) > _LEVELS[lvl]:
            continue
        if cats and e["category"].lower() not in cats:
            continue
        full = "%s: %s" % (e["category"], e["text"])
        if inc and not inc.search(full):
            continue
        if exc and exc.search(full):
            continue
        picked.append(e)
    dropped = max(0, len(picked) - limit)
    picked = picked[-limit:]
    lines = []
    for e in picked:
        head = ("[%s] " % e["time"][11:]) if e["time"] else ""
        tag = "" if e["level"] in ("Log", "Display") else (e["level"] + ": ")
        text = e["text"] if len(e["text"]) <= 2000 else e["text"][:2000] + " …（截断）"
        lines.append("%s%s%s%s" % (head, (e["category"] + ": ") if e["category"] else "", tag, text))
    out = {"file": str(path), "range": "上次读之后的新内容" if (mode == "new" and start) else "从编辑器启动开始",
           "entries_scanned": len(entries), "errors_in_range": counts["error"], "warnings_in_range": counts["warning"],
           "lines": lines}
    if dropped:
        out["omitted"] = "前面还有 %d 条符合条件，只给出最后 %d 条；加过滤条件或调大 limit" % (dropped, limit)
    if not entries:
        out["note"] = "这段时间日志没有新内容"
    return {"success": True, "result": out}
