# -*- coding: utf-8 -*-
"""Houdini 扩展工具（App 受信模板代码，经 ctx.app_houdini_python 在 Houdini 主线程执行）。

- run_rop                : 场景快照 + hython 子进程渲染/写缓存，不阻塞 Houdini
- capture_houdini_window : 截取 Houdini 主窗口或某个面板（系统窗口截图）
- save_as_hda            : subnet（或一组节点先折叠成 subnet）→ 数字资产
- set_node_flags / rename_node / set_parm_expression / set_keyframes : 小而常用的改动，带 undo 分组

模型给的字符串一律经 checkpoints.args_prelude（JSON 字面量）注入，绝不拼接进代码。
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List

from . import bg_jobs
from .checkpoints import args_prelude, snapshot_scene

FOREGROUND_MAX = 600

# ─────────────────────────── schema ───────────────────────────

_FLAG_KEYS = ("bypass", "template", "display", "render", "lock", "selectable")

TOOLS = [
    {"type": "function", "function": {
        "name": "run_rop",
        "description": "在独立 hython 进程里渲染/写出一个 ROP 或缓存节点（/out 下的 ROP、Karma/usdrender、"
                       "SOP 里的 ROP Geometry Output、File Cache 等），Houdini 不会被卡住。会先把当前场景存一份快照"
                       "（不改用户文件名）再在后台加载快照执行。默认后台运行，完成后系统自动通知你并列出输出文件，"
                       "图片输出可用 read_image 查看。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "ROP/缓存节点路径，如 /out/karma1、/obj/geo1/filecache1"},
            "frame_range": {"type": "array", "items": {"type": "number"},
                            "description": "可选 [起始, 结束, 步长]；省略则用节点自身设置"},
            "background": {"type": "boolean", "description": "是否后台运行，默认 true；false 时最多等待 600 秒"},
        }, "required": ["node_path"]}}},
    {"type": "function", "function": {
        "name": "capture_houdini_window",
        "description": "截取 Houdini 主窗口或指定面板（网络编辑器/参数面板/场景视图/渲染视图）的屏幕图像并传给你查看。"
                       "用于检查节点网络布局、参数面板状态、报错提示等界面信息；看几何效果优先用 capture_viewport。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string",
                       "enum": ["main_window", "network_editor", "parameter_editor", "scene_viewer", "render_view"],
                       "description": "截取目标，默认 main_window"},
        }, "required": []}}},
    {"type": "function", "function": {
        "name": "save_as_hda",
        "description": "把 subnet 节点（或先把一组节点折叠成 subnet）保存为数字资产 HDA，原节点变为该资产实例。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "subnet 节点路径；传 collapse_nodes 时可省略"},
            "collapse_nodes": {"type": "array", "items": {"type": "string"},
                               "description": "可选：同一网络下要先折叠成 subnet 的节点路径列表"},
            "type_name": {"type": "string", "description": "资产类型名，如 my_scatter 或 user::my_scatter::1.0"},
            "label": {"type": "string", "description": "Tab 菜单显示名，默认同 type_name"},
            "hda_path": {"type": "string", "description": "HDA 文件路径，默认 $HOUDINI_USER_PREF_DIR/otls/<type_name>.hda"},
            "version": {"type": "string", "description": "版本号字符串，可选"},
            "min_inputs": {"type": "integer", "description": "最少输入数，默认 0"},
            "max_inputs": {"type": "integer", "description": "最多输入数，默认取节点当前已连接输入数（至少 1）"},
            "install": {"type": "boolean", "description": "默认 true：原节点变成资产实例；false：只写出 HDA 文件，原节点不变"},
        }, "required": ["type_name"]}}},
    {"type": "function", "function": {
        "name": "set_node_flags",
        "description": "批量设置节点标志：bypass/template/display/render/lock/selectable（只传要改的）。支持 Ctrl+Z 撤销。",
        "parameters": {"type": "object", "properties": {
            "node_paths": {"type": "array", "items": {"type": "string"}, "description": "节点路径列表"},
            "node_path": {"type": "string", "description": "单个节点路径（与 node_paths 二选一）"},
            "bypass": {"type": "boolean", "description": "旁通"},
            "template": {"type": "boolean", "description": "模板显示"},
            "display": {"type": "boolean", "description": "显示标志"},
            "render": {"type": "boolean", "description": "渲染标志"},
            "lock": {"type": "boolean", "description": "锁定（hard lock）"},
            "selectable": {"type": "boolean", "description": "视口可选"},
        }, "required": []}}},
    {"type": "function", "function": {
        "name": "rename_node",
        "description": "重命名节点。返回新路径。支持 Ctrl+Z 撤销。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "节点路径"},
            "new_name": {"type": "string", "description": "新名称（字母数字下划线）"},
            "unique_name": {"type": "boolean", "description": "重名时自动加后缀，默认 false（重名则报错）"},
        }, "required": ["node_path", "new_name"]}}},
    {"type": "function", "function": {
        "name": "set_parm_expression",
        "description": "给参数设置表达式（如 $F*0.1、ch(\"../ctrl/amp\")、Python 表达式）。返回当前帧求值结果。支持 Ctrl+Z 撤销。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "节点路径"},
            "parm_name": {"type": "string", "description": "单个参数名（向量参数用分量名，如 tx、ty）"},
            "expression": {"type": "string", "description": "表达式文本"},
            "language": {"type": "string", "enum": ["hscript", "python"], "description": "表达式语言，默认 hscript"},
        }, "required": ["node_path", "parm_name", "expression"]}}},
    {"type": "function", "function": {
        "name": "set_keyframes",
        "description": "给参数打关键帧。keys 为 [{frame, value, slope?}] 列表。支持 Ctrl+Z 撤销。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "节点路径"},
            "parm_name": {"type": "string", "description": "单个参数名（向量参数用分量名，如 tx）"},
            "keys": {"type": "array", "items": {"type": "object", "properties": {
                "frame": {"type": "number"}, "value": {"type": "number"},
                "slope": {"type": "number", "description": "可选：出切线斜率"}},
                "required": ["frame", "value"]}, "description": "关键帧列表"},
            "clear_existing": {"type": "boolean", "description": "先清除已有关键帧，默认 false"},
        }, "required": ["node_path", "parm_name", "keys"]}}},
]

READONLY = {"capture_houdini_window"}
CONFIRM = {"run_rop", "save_as_hda", "set_node_flags", "rename_node", "set_parm_expression", "set_keyframes"}
DEFERRED: set = set()


# ─────────────────────────── helpers ───────────────────────────

def _hpy(ctx, code: str, timeout: float = 120.0, undo_label: str = "") -> Dict[str, Any]:
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is None:
        return {"success": False, "error": "当前环境不支持 Houdini 执行", "value": None, "stdout": ""}
    res = fn(code, timeout=timeout, undo_label=undo_label) if undo_label else fn(code, timeout=timeout)
    if not isinstance(res, dict):
        return {"success": False, "error": "Houdini 返回异常", "value": None, "stdout": ""}
    return res


def _err_text(res: dict) -> str:
    e = str(res.get("error") or "执行失败")
    # app_exec 的错误带 traceback：给模型看首行足够
    first = e.strip().splitlines()[0] if e.strip() else e
    return first[:800]


def _value_result(res: dict, fmt) -> dict:
    if not res.get("success"):
        return {"success": False, "error": _err_text(res)}
    val = res.get("value")
    if isinstance(val, dict) and val.get("error"):
        return {"success": False, "error": str(val["error"])}
    return {"success": True, "result": fmt(val)}


# ─────────────────────────── run_rop ───────────────────────────

_OUTPUT_PARMS = ("vm_picture", "picture", "sopoutput", "lopoutput", "outputimage", "copoutput",
                 "dopoutput", "file", "filename", "ar_picture", "RS_outputFileNamePrefix")

_ROP_PREPARE = r'''
_n = hou.node(_A["node_path"])
if _n is None:
    _result = {"error": "节点不存在: " + _A["node_path"]}
else:
    _mode = None
    _button = ""
    if callable(getattr(_n, "render", None)):
        _mode = "render"
    else:
        for _bn in ("execute", "executebackground"):
            _bp = _n.parm(_bn)
            if _bp is not None:
                try:
                    if _bp.parmTemplate().type() == hou.parmTemplateType.Button:
                        _mode, _button = "button", _bn
                        break
                except Exception:
                    pass
    if _mode is None:
        _result = {"error": "节点 %s（%s）既没有 render() 也没有 execute 按钮，不是可执行的 ROP/缓存节点"
                   % (_n.path(), _n.type().name())}
    else:
        _fr = list(_A.get("frame_range") or [])
        if not _fr:
            try:
                _tr = _n.parm("trange")
                if _tr is not None and _tr.eval() != 0 and _n.parm("f1") is not None:
                    _fr = [_n.parm("f1").eval(), _n.parm("f2").eval(),
                           (_n.parm("f3").eval() if _n.parm("f3") is not None else 1)]
            except Exception:
                _fr = []
        if not _fr:
            _fr = [hou.frame(), hou.frame(), 1]
        if len(_fr) == 2:
            _fr.append(1)
        _frames = []
        _f = float(_fr[0])
        _step = float(_fr[2]) if float(_fr[2]) > 0 else 1.0
        while _f <= float(_fr[1]) + 1e-6 and len(_frames) < 2000:
            _frames.append(_f)
            _f += _step
        _outs = {}
        for _pn in _A["output_parms"]:
            _p = _n.parm(_pn)
            if _p is None:
                continue
            _vals = []
            for _fv in _frames[:200]:
                try:
                    _v = _p.evalAtFrame(_fv)
                except Exception:
                    _v = None
                if isinstance(_v, str) and _v and _v not in _vals:
                    _vals.append(_v)
            if _vals:
                _outs[_pn] = _vals
        _result = {"mode": _mode, "button": _button, "type": _n.type().name(),
                   "frame_range": [float(_fr[0]), float(_fr[1]), float(_fr[2])],
                   "n_frames": len(_frames), "outputs": _outs,
                   "version": hou.applicationVersionString(),
                   "hip_path": hou.hipFile.path(),
                   "env": {"JOB": hou.getenv("JOB") or "", "HIP": hou.getenv("HIP") or ""}}
'''

# hython 侧执行脚本（模板固定；参数从 cfg json 文件读，不做任何字符串拼接）
_HYTHON_SCRIPT = r'''# -*- coding: utf-8 -*-
import json, os, sys, time
import hou

cfg = json.load(open(sys.argv[1], encoding="utf-8"))
t0 = time.time()
print("[run_rop] loading snapshot", cfg["snapshot"], flush=True)
try:
    hou.hipFile.load(cfg["snapshot"], suppress_save_prompt=True, ignore_load_warnings=True)
except hou.LoadWarning as e:
    print("[run_rop] load warning:", e, flush=True)
if cfg.get("orig_hip"):
    # 让 $HIP/$HIPNAME 与用户场景一致，输出路径解析才和 GUI 里相同
    hou.hipFile.setName(cfg["orig_hip"])
n = hou.node(cfg["node_path"])
if n is None:
    print("[run_rop] ERROR node not found:", cfg["node_path"], flush=True)
    sys.exit(2)
fr = cfg.get("frame_range") or []
ok = True
try:
    if cfg["mode"] == "render":
        n.render(frame_range=tuple(fr), verbose=True, output_progress=True)
    else:
        if fr:
            for pn, v in (("trange", 1), ("f1", fr[0]), ("f2", fr[1]), ("f3", fr[2] if len(fr) > 2 else 1)):
                p = n.parm(pn)
                if p is not None:
                    try:
                        p.deleteAllKeyframes()
                        p.set(v)
                    except Exception as e:
                        print("[run_rop] set %s failed: %s" % (pn, e), flush=True)
        n.parm(cfg["button"]).pressButton()
except hou.OperationFailed as e:
    ok = False
    print("[run_rop] ERROR render failed:", e, flush=True)
try:
    errs = n.errors()
    if errs:
        ok = False
        print("[run_rop] node errors:", " | ".join(errs), flush=True)
except Exception:
    pass
found, missing = [], []
for path in cfg.get("expected") or []:
    (found if os.path.exists(path) else missing).append(path)
print("[run_rop] done in %.1fs" % (time.time() - t0), flush=True)
print("HAGENT_RESULT " + json.dumps({"ok": ok, "found": found, "missing": missing}), flush=True)
sys.exit(0 if ok else 1)
'''


def _expected_files(outputs: Dict[str, List[str]]) -> List[str]:
    out: List[str] = []
    for vals in outputs.values():
        for v in vals:
            p = os.path.normpath(v)
            if p not in out:
                out.append(p)
    return out


def _parse_result(text: str) -> dict:
    for line in reversed((text or "").splitlines()):
        if line.startswith("HAGENT_RESULT "):
            try:
                return json.loads(line[len("HAGENT_RESULT "):])
            except Exception:
                return {}
    return {}


_IMG_EXT = (".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".hdr", ".pic", ".rat", ".bmp", ".webp")


def _outputs_hint(expected: List[str], found=None, missing=None) -> str:
    if found is None:
        show = expected[:20]
        lines = ["预期输出文件（%d 个）：" % len(expected)] + ["  " + p for p in show]
        if len(expected) > 20:
            lines.append("  …另有 %d 个" % (len(expected) - 20))
    else:
        lines = ["已生成 %d 个，缺失 %d 个。" % (len(found), len(missing or []))]
        lines += ["  ✓ " + p for p in found[:20]]
        lines += ["  ✗ " + p for p in (missing or [])[:10]]
    if any(p.lower().endswith(_IMG_EXT) for p in expected):
        lines.append("图片输出可用 read_image(path=...) 查看（exr/hdr 会自动转 png）。")
    return "\n".join(lines)


def _run_rop(ctx, kw: dict) -> dict:
    node_path = str(kw.get("node_path") or "").strip()
    if not node_path:
        return {"success": False, "error": "缺少 node_path"}
    fr = kw.get("frame_range") or []
    try:
        fr = [float(x) for x in fr][:3]
    except Exception:
        return {"success": False, "error": "frame_range 必须是数字数组 [start, end, step]"}
    if fr and len(fr) < 2:
        return {"success": False, "error": "frame_range 至少需要 [start, end]"}
    background = kw.get("background")
    background = True if background is None else bool(background)

    prep = _hpy(ctx, args_prelude({"node_path": node_path, "frame_range": fr,
                                   "output_parms": list(_OUTPUT_PARMS)}) + _ROP_PREPARE, timeout=60)
    if not prep.get("success"):
        return {"success": False, "error": _err_text(prep)}
    info = prep.get("value") or {}
    if not isinstance(info, dict) or info.get("error"):
        return {"success": False, "error": str((info or {}).get("error") or "ROP 准备失败")}

    cache = Path(ctx.app_cache_dir()) / "rop_snapshots"
    cache.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + os.urandom(2).hex()
    safe = re.sub(r"[^A-Za-z0-9_]+", "_", node_path.strip("/"))[:40] or "rop"
    snap = snapshot_scene(ctx, cache, "%s_%s.hip" % (stamp, safe), timeout=300)
    if not snap.get("success"):
        return {"success": False, "error": "保存场景快照失败: %s" % snap.get("error", "")}

    version = str(info.get("version") or snap.get("version") or "")
    env, hython = bg_jobs.hython_env(version)
    if not hython:
        return {"success": False, "error": "找不到与 Houdini %s 匹配的 hython，可执行文件不存在" % version}
    for k, v in (info.get("env") or {}).items():
        if k == "JOB" and v:
            env["JOB"] = v

    expected = _expected_files(info.get("outputs") or {})
    cfg = {"snapshot": snap["file"], "orig_hip": info.get("hip_path") or snap.get("hip_path", ""),
           "node_path": node_path, "frame_range": info.get("frame_range") or fr,
           "mode": info.get("mode"), "button": info.get("button", ""), "expected": expected[:5000]}
    cfg_path = cache / ("%s_%s.json" % (stamp, safe))
    script_path = cache / "hagent_run_rop.py"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    script_path.write_text(_HYTHON_SCRIPT, encoding="utf-8")
    command = '"%s" "%s" "%s"' % (hython, script_path, cfg_path)
    frs = cfg["frame_range"]
    label = "run_rop %s [%g-%g]" % (node_path, frs[0], frs[1]) if frs else "run_rop %s" % node_path
    cwd = os.path.dirname(cfg["orig_hip"]) if cfg["orig_hip"] and os.path.isdir(os.path.dirname(cfg["orig_hip"])) \
        else str(cache)
    mgr = bg_jobs.manager()

    if background:
        refusal = bg_jobs.memory_refusal()
        if refusal:
            return {"success": False, "error": refusal}
        job = mgr.start(command, cwd=cwd, env=env, label=label)
        bg_jobs.notify_on_done(ctx, job, hint=_outputs_hint(expected) if expected else
                               "未能预先解析输出路径，请查看日志中的输出信息。")
        return {"success": True, "job_id": job.id, "result":
                "已在后台启动 %s（job_id=%s，Houdini %s，%d 帧，模式 %s）。场景快照: %s\n"
                "完成后系统会自动通知你，期间可继续做别的事；中途看进度用 get_background_job(job_id=\"%s\")。\n%s"
                % (label, job.id, version, int(info.get("n_frames") or 0), info.get("mode"),
                   snap["file"], job.id, _outputs_hint(expected) if expected else "")}

    job = mgr.start(command, cwd=cwd, env=env, label=label, timeout=FOREGROUND_MAX)
    while not job.wait(0.5):
        stop = getattr(ctx, "app_stop_requested", None)
        if stop is not None and stop():
            mgr.stop(job.id)
            job.wait(5)
            return {"success": False, "error": "用户停止了渲染（已终止 hython 进程）"}
    text = job.read_all()
    if job.timed_out:
        return {"success": False, "error": "前台渲染超过 %ds 已终止，长任务请用 background=true。\n%s"
                % (FOREGROUND_MAX, text[-3000:])}
    r = _parse_result(text)
    hint = _outputs_hint(expected, r.get("found", []), r.get("missing", [])) if expected else ""
    ok = job.returncode == 0
    body = "%s 结束（退出码 %s，耗时 %.0fs）。\n%s\n--- 输出尾部 ---\n%s" % (
        label, job.returncode, (job.ended or time.time()) - job.started, hint, text[-4000:])
    res = {"success": ok, "result": body}
    if not ok:
        res["error"] = body[-4000:]
    return res


# ─────────────────────────── capture_houdini_window ───────────────────────────

_PANE_TYPES = {"network_editor": "NetworkEditor", "parameter_editor": "Parm",
               "scene_viewer": "SceneViewer", "render_view": "IPRViewer"}

_CAPTURE = r'''
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
_main = hou.qt.mainWindow()
_note = ""
_tab = None
_pt = _A.get("pane_type")
if _pt:
    _ptype = getattr(hou.paneTabType, _pt)
    _cands = [t for t in hou.ui.paneTabs() if t.type() == _ptype]
    _vis = [t for t in _cands if t.isCurrentTab()]
    _tab = (_vis or [None])[0]
    if _tab is None:
        _note = ("没有可见的该类型面板（%s），已改为截取整个主窗口。" % ("存在但不是当前标签页" if _cands else "未打开"))
# Houdini 的界面由显卡直接画，QWidget.grab() 只拿得到 Qt 自己画的内容（一片黑），要向系统要窗口的实际画面
def _window_image(_w):
    _os = __import__("os")
    if _os.name != "nt":
        return _w.screen().grabWindow(int(_w.winId())).toImage()
    import ctypes
    from ctypes import wintypes as _wt
    _u, _g, _int, _ptr = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.c_int, ctypes.c_void_p
    for _f, _res, _args in ((_u.GetClientRect, _wt.BOOL, [_wt.HWND, _ptr]), (_u.GetDC, _wt.HDC, [_wt.HWND]),
                            (_u.ReleaseDC, _int, [_wt.HWND, _wt.HDC]), (_u.PrintWindow, _wt.BOOL, [_wt.HWND, _wt.HDC, _wt.UINT]),
                            (_g.CreateCompatibleDC, _wt.HDC, [_wt.HDC]), (_g.CreateCompatibleBitmap, _wt.HBITMAP, [_wt.HDC, _int, _int]),
                            (_g.SelectObject, _wt.HGDIOBJ, [_wt.HDC, _wt.HGDIOBJ]), (_g.DeleteObject, _wt.BOOL, [_wt.HGDIOBJ]),
                            (_g.DeleteDC, _wt.BOOL, [_wt.HDC]),
                            (_g.GetDIBits, _int, [_wt.HDC, _wt.HBITMAP, _wt.UINT, _wt.UINT, _ptr, _ptr, _wt.UINT])):
        _f.restype, _f.argtypes = _res, _args
    _h, _r = int(_w.winId()), _wt.RECT()
    _u.GetClientRect(_h, ctypes.byref(_r))
    _cw, _ch = _r.right, _r.bottom
    if _cw < 1 or _ch < 1:
        raise RuntimeError("窗口没有可截取的画面")
    _dc = _u.GetDC(_h)
    _mem, _bmp = _g.CreateCompatibleDC(_dc), _g.CreateCompatibleBitmap(_dc, _cw, _ch)
    try:
        _old = _g.SelectObject(_mem, _bmp)
        _ok = _u.PrintWindow(_h, _mem, 3)       # PW_CLIENTONLY | PW_RENDERFULLCONTENT：被别的窗口挡住也能截
        _g.SelectObject(_mem, _old)
        _hdr = (ctypes.c_uint32 * 10)(40, _cw, (-_ch) & 0xffffffff, 1 | (32 << 16))
        _buf = ctypes.create_string_buffer(_cw * _ch * 4)
        if not _ok or not _g.GetDIBits(_mem, _bmp, 0, _ch, _buf, _hdr, 0):
            raise RuntimeError("系统没有返回窗口画面")
    finally:
        _g.DeleteObject(_bmp)
        _g.DeleteDC(_mem)
        _u.ReleaseDC(_h, _dc)
    return QtGui.QImage(_buf.raw, _cw, _ch, _cw * 4, QtGui.QImage.Format_RGB32).copy()

_win, _geo = _main, None
if _tab is not None and hasattr(_tab, "qtScreenGeometry"):
    _geo = _tab.qtScreenGeometry()
    _win = (_tab.qtParentWindow() if hasattr(_tab, "qtParentWindow") else None) or _main
    _win = _win.window()
elif _tab is not None:
    _note = "此 Houdini 版本不支持获取面板屏幕几何，已截取整个主窗口。"
if _win.isMinimized():
    raise RuntimeError("Houdini 窗口已最小化，截不到画面。请用户还原窗口后再截，或改用读取节点 / 参数的工具。")
_img = _window_image(_win)
if _geo is not None:
    _k = _img.width() / float(max(1, _win.width()))
    _tl = _win.mapFromGlobal(_geo.topLeft())
    _rect = QtCore.QRect(int(_tl.x() * _k), int(_tl.y() * _k), int(_geo.width() * _k), int(_geo.height() * _k)).intersected(_img.rect())
    if _rect.width() > 8 and _rect.height() > 8:
        _img = _img.copy(_rect)
    else:
        _note = "面板几何无效，已截取整个窗口。"
_small = _img.scaled(32, 32)
if all(QtGui.QColor(_small.pixel(_x, _y)).value() < 12 for _x in range(32) for _y in range(32)):
    raise RuntimeError("截到的画面全黑，没有可看的内容。看 3D 视口请用 capture_viewport，看网络和参数请用读取类工具。")
if _img.width() > _A["max_width"]:
    _img = _img.scaledToWidth(_A["max_width"], QtCore.Qt.SmoothTransformation)
_os = __import__("os")
_os.makedirs(_os.path.dirname(_A["out"]), exist_ok=True)
if not _img.save(_A["out"], "PNG"):
    raise RuntimeError("保存截图失败: " + _A["out"])
_result = {"file": _A["out"], "w": _img.width(), "h": _img.height(), "note": _note.strip()}
'''


def capture_code(target: str, out: str, max_width: int = 1600) -> str:
    return args_prelude({"pane_type": _PANE_TYPES.get(target, ""), "out": out,
                         "max_width": int(max_width)}) + _CAPTURE


def _capture(ctx, kw: dict) -> dict:
    target = str(kw.get("target") or "main_window").strip()
    if target != "main_window" and target not in _PANE_TYPES:
        return {"success": False, "error": "target 只能是 main_window/%s" % "/".join(_PANE_TYPES)}
    d = Path(ctx.app_cache_dir()) / "window_captures"
    d.mkdir(parents=True, exist_ok=True)
    out = str(d / ("%s_%s.png" % (time.strftime("%Y%m%d_%H%M%S"), target)))
    res = _hpy(ctx, capture_code(target, out), timeout=30)
    if not res.get("success"):
        return {"success": False, "error": _err_text(res)}
    val = res.get("value") or {}
    path = str(val.get("file") or out)
    try:
        b64 = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    except Exception as e:
        return {"success": False, "error": "读取截图失败: %s" % e}
    note = val.get("note") or ""
    return {"success": True, "error": "",
            "result": "已截取 Houdini %s（%s×%s px），图片已附在本消息中。文件: %s%s"
                      % (target, val.get("w"), val.get("h"), path, ("\n注意: " + note) if note else ""),
            "_viewport_image": b64, "_image_media_type": "image/png",
            "_image_note": "[Houdini 窗口截图: %s] 请查看图片内容并据此继续任务。" % target}


# ─────────────────────────── save_as_hda ───────────────────────────

_TYPE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")

_HDA = r'''
import os
_nodes = [p for p in (_A.get("collapse_nodes") or []) if p]
_n = None
if _nodes:
    _objs = [hou.node(p) for p in _nodes]
    _bad = [p for p, o in zip(_nodes, _objs) if o is None]
    if _bad:
        raise RuntimeError("节点不存在: " + ", ".join(_bad))
    _parents = set(o.parent().path() for o in _objs)
    if len(_parents) != 1:
        raise RuntimeError("collapse_nodes 必须在同一网络下")
    _n = _objs[0].parent().collapseIntoSubnet(_objs)
else:
    _n = hou.node(_A["node_path"])
    if _n is None:
        raise RuntimeError("节点不存在: " + _A["node_path"])
if not _n.canCreateDigitalAsset():
    raise RuntimeError("节点 %s（%s）不能直接创建数字资产（通常需要 subnet）" % (_n.path(), _n.type().name()))
_hda_path = _A.get("hda_path") or ""
if not _hda_path:
    _pref = hou.getenv("HOUDINI_USER_PREF_DIR") or os.path.expanduser("~")
    _safe = _A["type_name"].replace("::", "_").replace(":", "_")
    _hda_path = os.path.join(_pref, "otls", _safe + ".hda").replace("\\", "/")
else:
    _hda_path = hou.text.expandString(_hda_path) if hasattr(hou, "text") else hou.expandString(_hda_path)
os.makedirs(os.path.dirname(_hda_path), exist_ok=True)
_max = _A.get("max_inputs")
if _max is None:
    _max = max(1, len([i for i in _n.inputs() if i is not None]))
_min = int(_A.get("min_inputs") or 0)
_install = bool(_A.get("install", True))
# install 会把原节点换成资产实例，原来的 _n 随之失效：创建后只能用返回的 _asset
_category = _n.type().category().name()
_path = _n.path()
_asset = _n.createDigitalAsset(name=_A["type_name"], hda_file_name=_hda_path,
                               description=_A.get("label") or _A["type_name"],
                               min_num_inputs=_min, max_num_inputs=int(_max),
                               version=_A.get("version") or None,
                               change_node_type=_install)
_tn = _A["type_name"]
if _install:
    _tn = _asset.type().name()
    _path = _asset.path()
_result = {"type_name": _tn, "category": _category, "hda_path": _hda_path,
           "node": _path, "installed": _install, "collapsed": bool(_nodes)}
'''


def hda_code(args: dict) -> str:
    return args_prelude(args) + _HDA


def _save_as_hda(ctx, kw: dict) -> dict:
    tn = str(kw.get("type_name") or "").strip()
    if not tn or not _TYPE_NAME_RE.match(tn):
        return {"success": False, "error": "type_name 非法（字母/数字/下划线，可带 :: 命名空间与版本）"}
    node_path = str(kw.get("node_path") or "").strip()
    coll = [str(p) for p in (kw.get("collapse_nodes") or []) if str(p).strip()]
    if not node_path and not coll:
        return {"success": False, "error": "需要 node_path 或 collapse_nodes"}
    args = {"node_path": node_path, "collapse_nodes": coll, "type_name": tn,
            "label": str(kw.get("label") or ""), "hda_path": str(kw.get("hda_path") or ""),
            "version": str(kw.get("version") or ""),
            "min_inputs": kw.get("min_inputs"), "max_inputs": kw.get("max_inputs"),
            "install": True if kw.get("install") is None else bool(kw.get("install"))}
    res = _hpy(ctx, hda_code(args), timeout=180, undo_label="Houdini Agent: save_as_hda")
    return _value_result(res, lambda v: (
        "已创建数字资产 %s（%s），文件: %s。%s" % (
            v.get("type_name"), v.get("category"), v.get("hda_path"),
            ("节点 %s 已变为该资产实例。" % v.get("node")) if v.get("installed")
            else "原节点保持不变（install=false）。")))


# ─────────────────────────── 小工具 ───────────────────────────

_FLAGS = r'''
_spec = {"bypass": ("bypass", "Bypass"), "template": ("setTemplateFlag", "Template"),
         "display": ("setDisplayFlag", "Display"), "render": ("setRenderFlag", "Render"),
         "lock": ("setHardLocked", "Lock"), "selectable": ("setSelectableInViewport", "Selectable")}
_done, _errs = [], []
for _p in _A["paths"]:
    _n = hou.node(_p)
    if _n is None:
        _errs.append(_p + ": 节点不存在")
        continue
    _set = []
    for _k, _v in _A["flags"].items():
        _meth, _gf = _spec[_k]
        try:
            _m = getattr(_n, _meth, None)
            if callable(_m):
                _m(bool(_v))
            else:
                _n.setGenericFlag(getattr(hou.nodeFlag, _gf), bool(_v))
            _set.append("%s=%s" % (_k, bool(_v)))
        except Exception as _e:
            _errs.append("%s %s: %s" % (_p, _k, _e))
    if _set:
        _done.append("%s: %s" % (_n.path(), ", ".join(_set)))
_result = {"done": _done, "errors": _errs}
'''

_RENAME = r'''
_n = hou.node(_A["node_path"])
if _n is None:
    raise RuntimeError("节点不存在: " + _A["node_path"])
_old = _n.path()
_n.setName(_A["new_name"], unique_name=bool(_A["unique_name"]))
_result = {"old": _old, "new": _n.path()}
'''

_EXPR = r'''
_n = hou.node(_A["node_path"])
if _n is None:
    raise RuntimeError("节点不存在: " + _A["node_path"])
_p = _n.parm(_A["parm_name"])
if _p is None:
    _pt = _n.parmTuple(_A["parm_name"])
    if _pt is not None:
        raise RuntimeError("%s 是向量参数，请用分量名：%s" % (_A["parm_name"], ", ".join(x.name() for x in _pt)))
    raise RuntimeError("参数不存在: %s/%s" % (_n.path(), _A["parm_name"]))
_lang = hou.exprLanguage.Python if _A["language"] == "python" else hou.exprLanguage.Hscript
_p.setExpression(_A["expression"], language=_lang, replace_expression=True)
try:
    _val = _p.eval()
except Exception as _e:
    _val = "求值失败: %s" % _e
if not isinstance(_val, (int, float, str, bool)) and _val is not None:
    _val = str(_val)
_result = {"parm": _p.path(), "value": _val}
'''

_KEYS = r'''
_n = hou.node(_A["node_path"])
if _n is None:
    raise RuntimeError("节点不存在: " + _A["node_path"])
_p = _n.parm(_A["parm_name"])
if _p is None:
    _pt = _n.parmTuple(_A["parm_name"])
    if _pt is not None:
        raise RuntimeError("%s 是向量参数，请用分量名：%s" % (_A["parm_name"], ", ".join(x.name() for x in _pt)))
    raise RuntimeError("参数不存在: %s/%s" % (_n.path(), _A["parm_name"]))
if _A["clear_existing"]:
    _p.deleteAllKeyframes()
_ks = []
for _k in _A["keys"]:
    _kf = hou.Keyframe()
    _kf.setFrame(float(_k["frame"]))
    _kf.setValue(float(_k["value"]))
    if _k.get("slope") is not None:
        _kf.setSlope(float(_k["slope"]))
    _ks.append(_kf)
_p.setKeyframes(_ks)
_result = {"parm": _p.path(), "count": len(_ks), "total": len(_p.keyframes())}
'''


def flags_code(paths: List[str], flags: Dict[str, bool]) -> str:
    return args_prelude({"paths": paths, "flags": flags}) + _FLAGS


def _set_node_flags(ctx, kw: dict) -> dict:
    paths = [str(p).strip() for p in (kw.get("node_paths") or []) if str(p).strip()]
    if kw.get("node_path"):
        paths.append(str(kw["node_path"]).strip())
    if not paths:
        return {"success": False, "error": "需要 node_paths 或 node_path"}
    flags = {k: bool(kw[k]) for k in _FLAG_KEYS if kw.get(k) is not None}
    if not flags:
        return {"success": False, "error": "至少指定一个标志：%s" % "/".join(_FLAG_KEYS)}
    res = _hpy(ctx, flags_code(paths, flags), timeout=60, undo_label="Houdini Agent: set_node_flags")
    if not res.get("success"):
        return {"success": False, "error": _err_text(res)}
    v = res.get("value") or {}
    done, errs = v.get("done") or [], v.get("errors") or []
    text = "\n".join(["已设置:"] + done if done else ["未设置任何标志"])
    if errs:
        text += "\n失败:\n" + "\n".join(errs)
    out = {"success": bool(done), "result": text}
    if not done:
        out["error"] = text
    return out


def _rename(ctx, kw: dict) -> dict:
    np_, nn = str(kw.get("node_path") or "").strip(), str(kw.get("new_name") or "").strip()
    if not np_ or not nn:
        return {"success": False, "error": "需要 node_path 和 new_name"}
    code = args_prelude({"node_path": np_, "new_name": nn, "unique_name": bool(kw.get("unique_name"))}) + _RENAME
    res = _hpy(ctx, code, timeout=30, undo_label="Houdini Agent: rename_node")
    return _value_result(res, lambda v: "已重命名 %s → %s" % (v.get("old"), v.get("new")))


def _set_expr(ctx, kw: dict) -> dict:
    np_, pn = str(kw.get("node_path") or "").strip(), str(kw.get("parm_name") or "").strip()
    expr = kw.get("expression")
    if not np_ or not pn or expr is None:
        return {"success": False, "error": "需要 node_path、parm_name、expression"}
    lang = str(kw.get("language") or "hscript").lower()
    if lang not in ("hscript", "python"):
        return {"success": False, "error": "language 只能是 hscript 或 python"}
    code = args_prelude({"node_path": np_, "parm_name": pn, "expression": str(expr), "language": lang}) + _EXPR
    res = _hpy(ctx, code, timeout=30, undo_label="Houdini Agent: set_parm_expression")
    return _value_result(res, lambda v: "已设置表达式 %s（%s），当前帧值 = %r" % (v.get("parm"), lang, v.get("value")))


def _set_keys(ctx, kw: dict) -> dict:
    np_, pn = str(kw.get("node_path") or "").strip(), str(kw.get("parm_name") or "").strip()
    keys = kw.get("keys") or []
    if not np_ or not pn or not isinstance(keys, list) or not keys:
        return {"success": False, "error": "需要 node_path、parm_name 和非空 keys"}
    clean = []
    try:
        for k in keys:
            item = {"frame": float(k["frame"]), "value": float(k["value"])}
            if k.get("slope") is not None:
                item["slope"] = float(k["slope"])
            clean.append(item)
    except Exception:
        return {"success": False, "error": "keys 每项需要数字 frame 和 value（slope 可选）"}
    code = args_prelude({"node_path": np_, "parm_name": pn, "keys": clean,
                         "clear_existing": bool(kw.get("clear_existing"))}) + _KEYS
    res = _hpy(ctx, code, timeout=30, undo_label="Houdini Agent: set_keyframes")
    return _value_result(res, lambda v: "已在 %s 设置 %s 个关键帧（现共 %s 个）" % (
        v.get("parm"), v.get("count"), v.get("total")))


_HANDLERS = {
    "run_rop": _run_rop,
    "capture_houdini_window": _capture,
    "save_as_hda": _save_as_hda,
    "set_node_flags": _set_node_flags,
    "rename_node": _rename,
    "set_parm_expression": _set_expr,
    "set_keyframes": _set_keys,
}


def handle(ctx, name: str, kw: dict):
    fn = _HANDLERS.get(name)
    if fn is None:
        return None
    return fn(ctx, kw or {})
