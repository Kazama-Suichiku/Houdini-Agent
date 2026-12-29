# -*- coding: utf-8 -*-
"""场景检查点（对齐 Claude Code 的 rewind）。

- maybe_auto_checkpoint(ctx, tool_name, turn_id)：controller 在每个【会改场景】的工具执行前调用。
  本轮第一个改场景工具前存「改动前」快照；之后有改动且距上次快照满 PROGRESS_INTERVAL 秒，
  再存一份「进度」快照（每轮只留最新一份进度快照），长任务中途崩溃最多丢这段时间的活。
- finish_turn(ctx, turn_id)：一轮结束时若还有未快照的改动，存最终进度快照。
  都不覆盖用户的 .hip；快速失败、绝不抛异常。
- list_checkpoints / restore_checkpoint：查看与回滚。

快照技术（不改用户当前文件名）：临时把 $HOUDINI_BACKUP_DIR 指到目标目录后调用
hou.hipFile.saveAsBackup()（文档：写入 $HOUDINI_BACKUP_DIR 下的 *_bakN.hip，返回绝对路径），
再移动/改名到目标路径；若备份落到别处（环境变量未生效）同样移动过来，并清理我们新建的空 backup 目录。
saveAsBackup 不可用时才退回 hipFile.save(path)+setName(原名)，并给根节点写 userData 重新标脏，
避免用户以为已保存而丢改动。

snapshot_scene() 也被 houdini_extra.run_rop 复用。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional

KEEP_PER_SCENE = 20
PROGRESS_INTERVAL = 600   # 秒：长任务中途的进度快照间隔
RETRY_INTERVAL = 20       # 秒：首个快照没存成（Houdini 正忙、刚断开）时，隔多久才再试

# 权威来源：bridge/server.py _MUTATING（save_hip 不改场景内容，不需要检查点）
# + 本包新增的改场景工具。restore_checkpoint 自己会先存 pre-restore，故不在此列。
MUTATING_TOOLS = frozenset({
    "create_node", "create_nodes_batch", "create_wrangle_node", "delete_node",
    "set_node_parameter", "batch_set_parameters", "connect_nodes", "copy_node",
    "set_display_flag", "execute_python",
    "import_3d_asset",            # Meshy 导入会建节点
    "layout_nodes", "collapse_into_subnet", "undo_redo",
    "delete_selected",
    # houdini_extra
    "save_as_hda", "set_node_flags", "rename_node", "set_parm_expression", "set_keyframes",
    # node_code
    "edit_node_code",
})


# ─────────────────────────── 通用：传参 / 快照 ───────────────────────────

def args_prelude(args: Dict[str, Any]) -> str:
    """把（可能含模型字符串的）参数安全注入模板代码：JSON 再套一层 JSON 字符串字面量。
    json.dumps 默认 ensure_ascii=True，输出只含合法的 Python 字符串转义。"""
    lit = json.dumps(json.dumps(args, ensure_ascii=True), ensure_ascii=True)
    return "import json as _json\n_A = _json.loads(%s)\n" % lit


_SNAPSHOT_CODE = r'''
import os, shutil, time
_dest_dir = _A["dest_dir"]
_dest = os.path.join(_dest_dir, _A["file_name"])
os.makedirs(_dest_dir, exist_ok=True)
_orig_name = hou.hipFile.name()
_orig_path = hou.hipFile.path()
try:
    _dirty0 = bool(hou.hipFile.hasUnsavedChanges())
except Exception:
    _dirty0 = None
_fallback_bak_dir = os.path.join(os.path.dirname(_orig_path) or os.getcwd(), "backup")
_had_fallback_dir = os.path.isdir(_fallback_bak_dir)
_old_bd = hou.getenv("HOUDINI_BACKUP_DIR")
_method = "saveAsBackup"
_bak = None
try:
    hou.putenv("HOUDINI_BACKUP_DIR", _dest_dir.replace("\\", "/"))
    try:
        _bak = hou.hipFile.saveAsBackup()
    finally:
        try:
            if _old_bd is None:
                hou.unsetenv("HOUDINI_BACKUP_DIR")
            else:
                hou.putenv("HOUDINI_BACKUP_DIR", _old_bd)
        except Exception:
            pass
except Exception as _e:
    print("saveAsBackup failed:", _e)
    _bak = None
if _bak and os.path.isfile(_bak):
    if os.path.normcase(os.path.abspath(_bak)) != os.path.normcase(os.path.abspath(_dest)):
        shutil.move(_bak, _dest)
        _bd = os.path.dirname(os.path.abspath(_bak))
        if (os.path.normcase(_bd) == os.path.normcase(os.path.abspath(_fallback_bak_dir))
                and not _had_fallback_dir):
            try:
                if not os.listdir(_bd):
                    os.rmdir(_bd)
            except Exception:
                pass
else:
    # 兜底：Save As 到目标再改回原名；save 会清掉"未保存"标记 → 原来是脏的就重新标脏
    _method = "save+setName"
    hou.hipFile.save(_dest, save_to_recent_files=False)
    hou.hipFile.setName(_orig_name)
    if _dirty0 is not False:
        try:
            hou.node("/").setUserData("hagent_checkpoint", time.strftime("%Y-%m-%d %H:%M:%S"))
        except Exception:
            pass
if hou.hipFile.name() != _orig_name:
    hou.hipFile.setName(_orig_name)
try:
    _dirty1 = bool(hou.hipFile.hasUnsavedChanges())
except Exception:
    _dirty1 = None
_result = {"file": _dest, "size": os.path.getsize(_dest), "hip_path": _orig_path,
           "hip_name": _orig_name, "version": hou.applicationVersionString(),
           "method": _method, "dirty_before": _dirty0, "dirty_after": _dirty1}
'''


def snapshot_code(dest_dir: str, file_name: str) -> str:
    return args_prelude({"dest_dir": str(dest_dir), "file_name": str(file_name)}) + _SNAPSHOT_CODE


def snapshot_scene(ctx, dest_dir, file_name: str, timeout: float = 120.0) -> Dict[str, Any]:
    """在 Houdini 里把当前场景另存一份到 dest_dir/file_name，不改当前文件名。
    返回 {"success", "file", "size", "hip_path", "hip_name", "version", "method", "error"}。"""
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is None:
        return {"success": False, "error": "当前环境不支持 Houdini 执行"}
    res = fn(snapshot_code(str(dest_dir), file_name), timeout=timeout)
    if not isinstance(res, dict) or not res.get("success"):
        return {"success": False, "error": (res or {}).get("error") or "快照失败"}
    val = res.get("value")
    if not isinstance(val, dict) or not val.get("file"):
        return {"success": False, "error": "快照未返回文件路径: %r" % (val,)}
    out = dict(val)
    out["success"] = True
    return out


# ─────────────────────────── 存储布局 ───────────────────────────

def _root(ctx) -> Path:
    d = Path(ctx.app_cache_dir()) / "checkpoints"
    d.mkdir(parents=True, exist_ok=True)
    return d


def scene_key(hip_path: str) -> str:
    p = str(hip_path or "").strip() or "untitled.hip"
    stem = os.path.splitext(os.path.basename(p))[0] or "untitled"
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)[:40] or "scene"
    norm = os.path.normcase(os.path.abspath(p)).replace("\\", "/")
    return "%s_%s" % (stem, hashlib.sha1(norm.encode("utf-8")).hexdigest()[:10])


def _scene_dir(ctx, hip_path: str) -> Path:
    d = _root(ctx) / scene_key(hip_path)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index_path(d: Path) -> Path:
    return d / "index.json"


def _load_index(d: Path) -> List[dict]:
    try:
        data = json.loads(_index_path(d).read_text(encoding="utf-8"))
        return [e for e in data if isinstance(e, dict) and e.get("id")] if isinstance(data, list) else []
    except Exception:
        return []


def _save_index(d: Path, entries: List[dict]) -> None:
    tmp = _index_path(d).with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(_index_path(d)))


def prune(d: Path, keep: int = KEEP_PER_SCENE) -> List[dict]:
    """只保留最新 keep 个（按 time）；删掉多余的 .hip。返回保留的条目。"""
    entries = sorted(_load_index(d), key=lambda e: e.get("time", 0))
    drop, kept = entries[:-keep] if len(entries) > keep else [], entries[-keep:]
    for e in drop:
        try:
            (d / e.get("file_name", "")).unlink()
        except Exception:
            pass
    # 清掉索引里文件已不存在的条目
    kept = [e for e in kept if (d / e.get("file_name", "")).is_file()]
    _save_index(d, kept)
    return kept


_lock = threading.Lock()
# turn_id → {"saved": 本轮首个快照已存成, "last": 上次快照（或尝试）的时间, "dirty": 之后是否有改动,
#            "progress": 本轮进度快照 (目录, id)}
_turns: "OrderedDict[str, dict]" = OrderedDict()


def _current_hip(ctx) -> str:
    """优先问 Houdini（未命名场景也有路径），失败退回 ctx.app_active_hip()。"""
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is not None:
        try:
            res = fn("_result = hou.hipFile.path()", timeout=15)
            if isinstance(res, dict) and res.get("success") and res.get("value"):
                return str(res["value"])
        except Exception:
            pass
    try:
        return str(ctx.app_active_hip() or "")
    except Exception:
        return ""


def _connected(ctx) -> bool:
    if getattr(ctx, "app_session", None) is None:
        return False
    fn = getattr(ctx, "app_active_instance", None)
    if fn is None:
        return True
    try:
        inst = fn() or {}
    except Exception:
        return False
    return bool(inst)


def save_checkpoint(ctx, tool_name: str = "", turn_id: Any = "", note: str = "") -> Dict[str, Any]:
    """存一个检查点。返回 {"success", "entry"|"error"}。"""
    root = _root(ctx)
    incoming = root / "_incoming"
    ts = time.strftime("%Y%m%d_%H%M%S")
    turn_s = re.sub(r"[^A-Za-z0-9_-]+", "_", str(turn_id or "t"))[:24] or "t"
    fname = "%s_%s_%s.hip" % (ts, turn_s, os.urandom(2).hex())
    snap = snapshot_scene(ctx, incoming, fname, timeout=180.0)
    if not snap.get("success"):
        return snap
    hip_path = str(snap.get("hip_path") or "")
    d = _scene_dir(ctx, hip_path)
    src = Path(snap["file"])
    dst = d / fname
    shutil.move(str(src), str(dst))
    entry = {
        "id": dst.stem, "time": time.time(),
        "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "turn_id": str(turn_id or ""), "tool": tool_name, "note": note,
        "file_name": dst.name, "file": str(dst), "hip_path": hip_path,
        "hip_name": snap.get("hip_name", ""), "size": dst.stat().st_size,
        "version": snap.get("version", ""), "method": snap.get("method", ""),
    }
    with _lock:
        entries = _load_index(d)
        entries.append(entry)
        _save_index(d, entries)
        prune(d)
    return {"success": True, "entry": entry}


def _drop_entry(d: Path, cid: str) -> None:
    with _lock:
        entries = _load_index(d)
        for e in entries:
            if e.get("id") == cid:
                try:
                    (d / e.get("file_name", "")).unlink()
                except Exception:
                    pass
        _save_index(d, [e for e in entries if e.get("id") != cid])


def _save_progress(ctx, turn_id: Any, st: dict, tool_name: str) -> Optional[dict]:
    """存本轮进度快照，并删掉本轮上一份进度快照。"""
    res = save_checkpoint(ctx, tool_name=tool_name, turn_id=turn_id, note="进度")
    if not res.get("success"):
        print("[checkpoints] 进度快照失败:", str(res.get("error", ""))[:300])
        return None
    entry = res["entry"]
    prev = st.get("progress")
    if prev:
        _drop_entry(prev[0], prev[1])
    st["progress"] = (Path(entry["file"]).parent, entry["id"])
    st["last"], st["dirty"] = time.time(), False
    return entry


def maybe_auto_checkpoint(ctx, tool_name: str, turn_id: Any) -> Optional[dict]:
    """改场景的工具执行前调用：本轮首次存改动前快照，之后按间隔存进度快照。
    绝不抛异常；不需要/失败返回 None。"""
    try:
        if tool_name not in MUTATING_TOOLS or not getattr(ctx, "app_auto_checkpoint", True):
            return None
        key = str(turn_id)
        with _lock:
            st = _turns.get(key)
            if st is None:
                st = _turns[key] = {"saved": False, "last": 0.0, "dirty": False, "progress": None}
                while len(_turns) > 500:
                    _turns.popitem(last=False)
        if not _connected(ctx):
            st["dirty"] = True          # 工具执行时会自动重连，改动照样可能发生
            return None
        if not st["saved"]:
            if time.time() - st["last"] < RETRY_INTERVAL:
                return None
            # 前面的改场景工具没存成快照就执行了：现在存的已经不是改动前的样子，如实标注
            note = "本轮中途" if st["dirty"] else "改动前"
            st["dirty"] = True          # 即将执行的这个工具就是改动
            res = save_checkpoint(ctx, tool_name=tool_name, turn_id=turn_id, note=note)
            st["last"] = time.time()
            if not res.get("success"):
                print("[checkpoints] 自动检查点失败:", str(res.get("error", ""))[:300])
                return None
            st["saved"] = True
            return res.get("entry")
        # 快照取的是「本工具执行前」的状态，包含此前的所有改动
        due = st["dirty"] and time.time() - st["last"] >= PROGRESS_INTERVAL
        st["dirty"] = True
        if due:
            entry = _save_progress(ctx, turn_id, st, tool_name)
            st["dirty"] = True          # 本工具在快照之后执行
            return entry
        return None
    except Exception as e:
        try:
            print("[checkpoints] 自动检查点异常:", e)
        except Exception:
            pass
        return None


def finish_turn(ctx, turn_id: Any) -> Optional[dict]:
    """一轮结束：还有未快照的改动就存最终进度快照。绝不抛异常。"""
    try:
        with _lock:
            st = _turns.get(str(turn_id))
        if not st or not st.get("dirty") or not _connected(ctx):
            return None
        return _save_progress(ctx, turn_id, st, "")
    except Exception as e:
        try:
            print("[checkpoints] 结束快照异常:", e)
        except Exception:
            pass
        return None


def _fmt_size(n: int) -> str:
    return "%.1f MB" % (n / 1048576.0) if n >= 1048576 else "%.0f KB" % (n / 1024.0)


def _find(ctx, cid: str, hip: str):
    cid = str(cid or "").strip()
    if not cid:
        return None, None
    dirs = []
    if hip:
        dirs.append(_scene_dir(ctx, hip))
    dirs += [p for p in _root(ctx).iterdir() if p.is_dir() and p.name != "_incoming" and p not in dirs]
    for d in dirs:
        for e in _load_index(d):
            if e.get("id") == cid:
                return d, e
    return None, None


# ─────────────────────────── 工具 ───────────────────────────

TOOLS = [
    {"type": "function", "function": {
        "name": "list_checkpoints",
        "description": "列出当前场景的自动检查点（每轮第一次改场景前自动保存的整场景快照，每个场景保留最近 20 个）。"
                       "改坏了想回滚时先用它找 checkpoint_id，再 restore_checkpoint。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "restore_checkpoint",
        "description": "把场景回滚到某个检查点（先自动把当前状态存为 pre-restore 检查点，可再回滚回来）。"
                       "回滚后场景仍指向用户原文件路径但【尚未保存】，需用户自行保存才会落盘。",
        "parameters": {"type": "object", "properties": {
            "checkpoint_id": {"type": "string", "description": "list_checkpoints 返回的检查点 ID"},
        }, "required": ["checkpoint_id"]}}},
    {"type": "function", "function": {
        "name": "open_hip",
        "description": "在当前连接的 Houdini 里打开一个 .hip / .hiplc / .hipnc 场景文件（替换当前场景）。"
                       "当前场景有未保存的修改时，先自动存一份检查点（可用 restore_checkpoint 找回），不会弹保存对话框。"
                       "只在用户要求打开某个文件时使用。",
        "parameters": {"type": "object", "properties": {
            "file_path": {"type": "string", "description": "场景文件的绝对路径"},
        }, "required": ["file_path"]}}},
]
READONLY = {"list_checkpoints"}
CONFIRM = {"restore_checkpoint", "open_hip"}
DEFERRED: set = set()


_RESTORE_CODE = r'''
import time
hou.hipFile.load(_A["file"], suppress_save_prompt=True, ignore_load_warnings=True)
if _A["orig"]:
    hou.hipFile.setName(_A["orig"])
# 标脏：防止用户以为回滚已落盘
try:
    hou.node("/").setUserData("hagent_restored_from", _A["id"] + " @ " + time.strftime("%Y-%m-%d %H:%M:%S"))
except Exception:
    pass
_result = {"hip_path": hou.hipFile.path()}
'''


def restore_code(file: str, orig: str, cid: str) -> str:
    return args_prelude({"file": file, "orig": orig, "id": cid}) + _RESTORE_CODE


def _list(ctx) -> dict:
    hip = _current_hip(ctx)
    d = _scene_dir(ctx, hip)
    with _lock:
        entries = prune(d)
    if not entries:
        return {"success": True, "result": "当前场景（%s）还没有检查点。" % (hip or "未知")}
    lines = ["场景: %s（共 %d 个，最新在前）" % (hip or "未知", len(entries))]
    for e in reversed(entries):
        lines.append("- %s  %s  工具=%s%s  %s" % (
            e["id"], e.get("time_str", ""), e.get("tool", "") or "-",
            ("  备注=" + e["note"]) if e.get("note") else "", _fmt_size(int(e.get("size", 0)))))
    return {"success": True, "result": "\n".join(lines)}


def _restore(ctx, kw: dict) -> dict:
    cid = str(kw.get("checkpoint_id") or "").strip()
    if not cid:
        return {"success": False, "error": "缺少 checkpoint_id"}
    hip = _current_hip(ctx)
    d, entry = _find(ctx, cid, hip)
    if entry is None:
        return {"success": False, "error": "找不到检查点 %s（先用 list_checkpoints 查看）" % cid}
    path = d / entry.get("file_name", "")
    if not path.is_file():
        return {"success": False, "error": "检查点文件已丢失: %s" % path}
    pre = save_checkpoint(ctx, tool_name="restore_checkpoint", turn_id="pre-restore",
                          note="回滚到 %s 之前的状态" % cid)
    if not pre.get("success"):
        return {"success": False, "error": "回滚前保存当前状态失败，已中止回滚: %s" % pre.get("error", "")}
    orig = str(entry.get("hip_path") or hip or "")
    fn = getattr(ctx, "app_houdini_python")
    res = fn(restore_code(str(path), orig, cid), timeout=600)
    if not isinstance(res, dict) or not res.get("success"):
        return {"success": False, "error": "加载检查点失败: %s（回滚前状态已存为 %s）"
                % ((res or {}).get("error", ""), pre["entry"]["id"])}
    return {"success": True, "result":
            "已把场景回滚到检查点 %s（%s）。当前场景文件名仍为 %s，但回滚结果【尚未保存】——"
            "请提醒用户确认无误后手动保存（Ctrl+S）才会写入磁盘。回滚前的状态已存为检查点 %s，"
            "如需撤销本次回滚可 restore_checkpoint(checkpoint_id=\"%s\")。"
            % (cid, entry.get("time_str", ""), orig or "(未命名)", pre["entry"]["id"], pre["entry"]["id"])}


_OPEN_CODE = r'''
hou.hipFile.load(_A["file"], suppress_save_prompt=True, ignore_load_warnings=True)
_result = {"hip_path": hou.hipFile.path(), "nodes": len(hou.node("/obj").children())}
'''

HIP_EXTS = (".hip", ".hiplc", ".hipnc")


def _open_hip(ctx, kw: dict) -> dict:
    raw = str(kw.get("file_path") or "").strip().strip('"')
    if not raw:
        return {"success": False, "error": "缺少 file_path"}
    path = Path(os.path.expandvars(os.path.expanduser(raw)))
    if path.suffix.lower() not in HIP_EXTS:
        return {"success": False, "error": "只能打开 .hip / .hiplc / .hipnc 场景文件: %s" % raw}
    if not path.is_file():
        return {"success": False, "error": "文件不存在: %s" % path}
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is None or not _connected(ctx):
        return {"success": False, "error": "没有连接的 Houdini：先用 repair_houdini_connection 启动或连接 Houdini"}
    st = fn("_result = {'path': hou.hipFile.path(), 'dirty': bool(hou.hipFile.hasUnsavedChanges())}", timeout=30)
    if not isinstance(st, dict) or not st.get("success"):
        return {"success": False, "error": "读取当前场景状态失败: %s" % (st or {}).get("error", ""),
                "busy": bool((st or {}).get("busy"))}
    cur = st.get("value") or {}
    saved_note = ""
    if cur.get("dirty"):
        pre = save_checkpoint(ctx, tool_name="open_hip", turn_id="pre-open",
                              note="打开 %s 前未保存的场景" % path.name)
        if not pre.get("success"):
            return {"success": False, "error": "当前场景有未保存的修改，存检查点失败，已中止打开: %s"
                    % pre.get("error", "")}
        saved_note = ("原场景 %s 有未保存的修改，已存为检查点 %s（list_checkpoints 在原场景下可见，"
                      "restore_checkpoint 可找回）。" % (cur.get("path") or "untitled.hip", pre["entry"]["id"]))
    res = fn(args_prelude({"file": str(path).replace("\\", "/")}) + _OPEN_CODE, timeout=600)
    if not isinstance(res, dict) or not res.get("success"):
        return {"success": False, "error": "打开失败: %s" % (res or {}).get("error", ""),
                "busy": bool((res or {}).get("busy"))}
    val = res.get("value") or {}
    return {"success": True, "result": "已打开 %s（/obj 下 %s 个节点）。%s"
            % (val.get("hip_path") or path, val.get("nodes", "?"), saved_note)}


def handle(ctx, name: str, kw: dict):
    if name == "open_hip":
        return _open_hip(ctx, kw)
    if name == "list_checkpoints":
        return _list(ctx)
    if name == "restore_checkpoint":
        return _restore(ctx, kw)
    return None
