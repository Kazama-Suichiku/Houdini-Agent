# -*- coding: utf-8 -*-
"""Blender 场景检查点：每轮第一次改 Blender 场景前，把整个场景另存一份 .blend（不改用户的文件名和未保存状态）。

存在 <data_root>/checkpoints/blender/<文件键>/，每个 .blend 保留最近 KEEP 份。回滚 = 先把当前状态再存一份，
然后在 Blender 里打开那份快照（Blender 不能改已打开文件的路径，所以回滚后文件名是快照文件，要用户确认后另存回原路径）。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from houdini_agent.utils.app_dirs import data_path

KEEP = 10
_lock = threading.Lock()
_done_turns: Dict[tuple, float] = {}      # (端口, 轮次) → 存档时间：每轮只存一次


def root() -> Path:
    return data_path("checkpoints", "blender")


def file_key(path: str, pid: Any = "") -> str:
    """同一个 .blend 的快照放一起；未保存的新文件按 Blender 进程分。回滚打开的副本沿用原文件的键。"""
    side = Path(str(path) + ".source.json") if path else None
    if side is not None and side.is_file():
        try:
            return json.loads(side.read_text(encoding="utf-8"))["key"]
        except Exception:
            pass
    if path:
        p = os.path.normcase(os.path.abspath(path))
        return "%s_%s" % (Path(path).stem[:40], hashlib.sha1(p.encode("utf-8")).hexdigest()[:10])
    return "untitled_%s" % pid


def origin(path: str) -> str:
    """回滚打开的副本 → 它对应的原 .blend（未保存的新文件为空）；普通文件原样返回。"""
    side = Path(str(path) + ".source.json") if path else None
    if side is not None and side.is_file():
        try:
            return json.loads(side.read_text(encoding="utf-8")).get("blend") or ""
        except Exception:
            return ""
    return path or ""


def _dir(key: str) -> Path:
    return root() / key


def _load(d: Path) -> List[dict]:
    try:
        return json.loads((d / "index.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def _store(d: Path, entries: List[dict]) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")


def _prune(d: Path, entries: List[dict]) -> List[dict]:
    entries = [e for e in entries if (d / e["file_name"]).is_file()]
    for e in entries[:-KEEP]:
        try:
            (d / e["file_name"]).unlink()
        except OSError:
            pass
    return entries[-KEEP:]


def save(call, inst: dict, tool: str = "", note: str = "") -> Dict[str, Any]:
    """call(tool, args) 在当前 Blender 执行桥接工具；inst 是 client.active() 的实例信息。"""
    key = file_key(inst.get("file") or "", inst.get("pid"))
    d = _dir(key)
    cid = time.strftime("bl_%Y%m%d_%H%M%S_") + os.urandom(2).hex()
    target = d / (cid + ".blend")
    res = call("snapshot", {"path": str(target)})
    if not res.get("success"):
        return {"success": False, "error": res.get("error") or "保存快照失败"}
    r = res.get("result") or {}
    entry = {"id": cid, "file_name": target.name, "time": time.time(), "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
             "tool": tool, "note": note, "blend": origin(r.get("file") or ""), "size": int(r.get("bytes") or 0)}
    with _lock:
        entries = _prune(d, _load(d) + [entry])
        _store(d, entries)
    return {"success": True, "entry": entry}


def auto(ctx, call, inst: dict, tool: str) -> Optional[dict]:
    """本轮第一次改这个 Blender 前存一份；失败不挡工具执行。"""
    turn = str(getattr(ctx, "_turn_id", "") or "")
    if not turn:
        return None
    k = (inst.get("port"), turn)
    with _lock:
        if k in _done_turns:
            return None
        _done_turns[k] = time.time()
        for old in sorted(_done_turns, key=_done_turns.get)[:-200]:
            _done_turns.pop(old, None)
    try:
        return save(call, inst, tool)
    except Exception as e:
        return {"success": False, "error": str(e)}


def entries_for(inst: dict) -> List[dict]:
    d = _dir(file_key(inst.get("file") or "", inst.get("pid")))
    return [dict(e, path=str(d / e["file_name"])) for e in reversed(_load(d)) if (d / e["file_name"]).is_file()]


def find(cid: str) -> Optional[dict]:
    if not root().is_dir():
        return None
    for d in root().iterdir():
        if d.name == "restored":
            continue
        for e in _load(d):
            if e.get("id") == cid and (d / e["file_name"]).is_file():
                return dict(e, path=str(d / e["file_name"]))
    return None


def _size(n: int) -> str:
    return "%.1f MB" % (n / 1048576.0) if n >= 1048576 else "%d KB" % max(1, n // 1024)


def list_text(inst: dict) -> str:
    es = entries_for(inst)
    name = origin(inst.get("file") or "") or "未保存的新文件"
    if not es:
        return "%s 还没有检查点（每轮第一次改 Blender 场景前自动保存）。" % name
    lines = ["%s 的检查点（最新在前，共 %d 个）：" % (name, len(es))]
    for e in es:
        lines.append("- %s  %s  %s%s  %s" % (e["id"], e["time_str"], e.get("tool") or "-",
                                             ("  " + e["note"]) if e.get("note") else "", _size(int(e.get("size") or 0))))
    return "\n".join(lines)


def restore(call, inst: dict, cid: str) -> Dict[str, Any]:
    e = find(str(cid or "").strip())
    if e is None:
        return {"success": False, "error": "找不到检查点 %s（先 blender_list_checkpoints）" % cid}
    pre = save(call, inst, "blender_restore_checkpoint", "回滚到 %s 之前的状态" % cid)
    if not pre.get("success"):
        return {"success": False, "error": "回滚前保存当前状态失败，已中止：%s" % pre.get("error")}
    work = root() / "restored" / ("%s_%s.blend" % (Path(e.get("blend") or "untitled").stem[:40], cid))
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(e["path"], work)          # 打开副本：用户在回滚后按 Ctrl+S 不会改掉检查点本身
    Path(str(work) + ".source.json").write_text(json.dumps(
        {"key": file_key(inst.get("file") or "", inst.get("pid")), "blend": e.get("blend") or ""}), encoding="utf-8")
    res = call("open_file", {"path": str(work), "discard_changes": True})
    if not res.get("success"):
        return {"success": False, "error": "打开检查点失败：%s（回滚前的状态已存为 %s）" % (res.get("error"), pre["entry"]["id"])}
    orig = e.get("blend") or ""
    tail = ('确认无误后用 blender_save(path="%s") 存回原文件（会覆盖它），或另存到别处；在保存之前，原文件没有被改动。' % orig) if orig \
        else "原来是未保存的新文件：要保留就用 blender_save(path=…) 另存。"
    return {"success": True, "result": "已在 Blender 里打开检查点 %s（%s）的副本 %s。%s"
                                        "回滚前的状态已存为检查点 %s，可以再滚回去。"
                                        % (cid, e["time_str"], work, tail, pre["entry"]["id"])}
