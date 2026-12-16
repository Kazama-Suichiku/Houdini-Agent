# -*- coding: utf-8 -*-
"""core/app_tools/houdini_extra：模板代码可编译、字符串 JSON 转义、run_rop 走 hython 后台任务。"""
import ast
import base64
import json
import os
import struct
import zlib
from pathlib import Path

import pytest

from houdini_agent.core.app_tools import bg_jobs, houdini_extra as hx
from houdini_agent.core import app_tools

EVIL = 'a"b\'c\n"""); import os; os.system("calc") #\\'


def _prelude_args(code):
    lines = code.split("\n")
    g = {}
    exec(lines[0] + "\n" + lines[1], g)
    return g["_A"]


def _no_injection(code):
    """除 prelude 的字面量外，代码里不应出现注入片段；整段必须能编译。"""
    compile(code, "<t>", "exec")
    body = "\n".join(code.split("\n")[2:])
    assert "os.system" not in body
    # prelude 只有一条赋值语句 + import
    tree = ast.parse("\n".join(code.split("\n")[:2]))
    assert len(tree.body) == 2


def _png_bytes():
    raw = b"\x00\xff\x00\x00"
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class FakeCtx:
    def __init__(self, tmp, values=None):
        self.tmp = Path(tmp)
        self.calls = []
        self.values = values or {}
        self.feedback = []
        self.app_session = object()

    def app_cache_dir(self):
        return self.tmp

    def app_active_hip(self):
        return "D:/proj/shot.hip"

    def app_active_instance(self):
        return {"active": True, "houdini": "20.5.410"}

    def app_enqueue_feedback(self, text, label="", sid=None):
        self.feedback.append((text, label))

    def app_houdini_python(self, code, timeout=None, undo_label=""):
        _no_injection(code)
        self.calls.append({"code": code, "undo": undo_label, "args": _prelude_args(code)})
        for marker, val in self.values.items():
            if marker in code:
                v = val(code) if callable(val) else val
                return {"success": True, "stdout": "", "error": "", "value": v}
        return {"success": True, "stdout": "", "error": "", "value": {}}


def test_module_registered_and_sets():
    names = {t["function"]["name"] for t in hx.TOOLS}
    assert {"run_rop", "capture_houdini_window", "save_as_hda", "set_node_flags",
            "rename_node", "set_parm_expression", "set_keyframes"} <= names
    assert hx.READONLY == {"capture_houdini_window"}
    for n in ("save_as_hda", "set_node_flags", "rename_node", "set_parm_expression", "set_keyframes"):
        assert n in hx.CONFIRM
    assert "run_rop" in app_tools.names(app_tools.all_schemas())
    assert "list_checkpoints" in app_tools.readonly_names()
    assert hx.handle(None, "not_mine", {}) is None


def test_all_templates_compile_with_evil_strings():
    from houdini_agent.core.app_tools.checkpoints import args_prelude
    for tmpl in (hx._ROP_PREPARE, hx._CAPTURE, hx._HDA, hx._FLAGS, hx._RENAME, hx._EXPR, hx._KEYS):
        code = args_prelude({"x": EVIL, "node_path": EVIL}) + tmpl
        _no_injection(code)
        assert _prelude_args(code)["x"] == EVIL
    compile(hx._HYTHON_SCRIPT, "<hython>", "exec")


@pytest.mark.parametrize("tool,kw,undo", [
    ("rename_node", {"node_path": EVIL, "new_name": EVIL}, "rename_node"),
    ("set_parm_expression", {"node_path": EVIL, "parm_name": "tx", "expression": EVIL}, "set_parm_expression"),
    ("set_keyframes", {"node_path": EVIL, "parm_name": "tx",
                       "keys": [{"frame": 1, "value": 0}, {"frame": 24, "value": 2.5, "slope": 0}]}, "set_keyframes"),
    ("set_node_flags", {"node_paths": [EVIL, "/obj/geo1"], "bypass": True, "display": False}, "set_node_flags"),
    ("save_as_hda", {"node_path": EVIL, "type_name": "user::tool::1.0", "label": EVIL, "hda_path": EVIL},
     "save_as_hda"),
])
def test_small_tools_escape_and_undo(tmp_path, tool, kw, undo):
    ctx = FakeCtx(tmp_path)
    res = hx.handle(ctx, tool, kw)
    assert ctx.calls, res
    call = ctx.calls[-1]
    assert call["undo"] == "Houdini Agent: " + undo
    a = call["args"]
    flat = json.dumps(a)
    assert json.dumps(EVIL)[1:-1] in flat     # 原样（转义后）传入
    if tool == "set_node_flags":
        assert a["flags"] == {"bypass": True, "display": False}
    if tool == "set_keyframes":
        assert a["keys"][1] == {"frame": 24.0, "value": 2.5, "slope": 0.0}


def test_input_validation(tmp_path):
    ctx = FakeCtx(tmp_path)
    assert not hx.handle(ctx, "save_as_hda", {"node_path": "/obj/x", "type_name": 'bad"name'})["success"]
    assert not hx.handle(ctx, "set_node_flags", {"node_path": "/obj/x"})["success"]
    assert not hx.handle(ctx, "set_parm_expression", {"node_path": "/obj/x", "parm_name": "tx",
                                                      "expression": "1", "language": "vex"})["success"]
    assert not hx.handle(ctx, "set_keyframes", {"node_path": "/a", "parm_name": "tx",
                                                "keys": [{"frame": "x"}]})["success"]
    assert not hx.handle(ctx, "run_rop", {"node_path": "/out/a", "frame_range": [1]})["success"]
    assert ctx.calls == []


def test_capture_returns_image(tmp_path):
    def fake_capture(code):
        out = _prelude_args(code)["out"]
        os.makedirs(os.path.dirname(out), exist_ok=True)
        Path(out).write_bytes(_png_bytes())
        return {"file": out, "w": 1, "h": 1, "note": ""}
    ctx = FakeCtx(tmp_path, {"hou.qt.mainWindow": fake_capture})
    res = hx.handle(ctx, "capture_houdini_window", {"target": "network_editor"})
    assert res["success"], res
    assert base64.b64decode(res["_viewport_image"]).startswith(b"\x89PNG")
    assert res["_image_media_type"] == "image/png"
    assert ctx.calls[0]["args"]["pane_type"] == "NetworkEditor"
    assert ctx.calls[0]["args"]["max_width"] == 1600
    assert not hx.handle(ctx, "capture_houdini_window", {"target": "x"})["success"]


def _run_capture(tmp_path, img, pane=None, minimized=False):
    """真跑一遍 Houdini 里执行的截图代码：hou 和窗口是假的，窗口画面用 img 代替。"""
    from types import SimpleNamespace as NS
    from PySide6.QtCore import QPoint, QRect
    win = NS(isMinimized=lambda: minimized, width=lambda: img.width() // 2,      # 200% 缩放
             mapFromGlobal=lambda p: p - QPoint(100, 100))
    win.window = lambda: win
    tab = NS(type=lambda: "net", isCurrentTab=lambda: True, qtScreenGeometry=lambda: QRect(*pane) if pane else None,
             qtParentWindow=lambda: win)
    hou = NS(qt=NS(mainWindow=lambda: win), paneTabType=NS(NetworkEditor="net"), ui=NS(paneTabs=lambda: [tab]))
    code = hx.capture_code("network_editor" if pane else "main_window", str(tmp_path / "c" / "a.png"))
    assert ".grab()" not in code.replace("QWidget.grab()", "")       # 拿不到 Houdini 自绘的界面
    code = code.replace("_img = _window_image(_win)", "_img = IMG")
    ns = {"hou": hou, "IMG": img}
    exec(code, ns)
    return ns["_result"]


def test_capture_crops_pane_and_refuses_useless_pictures(tmp_path):
    from PySide6.QtGui import QColor, QImage, QPainter
    img = QImage(800, 600, QImage.Format_RGB32)
    img.fill(QColor(60, 60, 60))
    with pytest.raises(RuntimeError, match="最小化"):
        _run_capture(tmp_path, img, minimized=True)
    p = QPainter(img)
    p.fillRect(400, 200, 200, 100, QColor(255, 0, 0))
    p.end()
    r = _run_capture(tmp_path, img, pane=(300, 200, 100, 50))        # 屏幕坐标、未缩放
    out = QImage(r["file"])
    assert (r["w"], r["h"]) == (200, 100) and r["note"] == ""
    assert all(out.pixelColor(x, y).red() == 255 for x, y in ((0, 0), (199, 99)))
    img.fill(QColor(0, 0, 0))
    with pytest.raises(RuntimeError, match="全黑"):
        _run_capture(tmp_path, img)


class FakeJob:
    def __init__(self, cmd, kw):
        self.id = "job1"
        self.command = cmd
        self.kw = kw
        self.log_path = Path("x.log")
        self.timed_out = False
        self.returncode = 0
        self.started = 0.0
        self.ended = 1.0
        self.running = False

    def wait(self, t=None):
        return True

    def read_all(self):
        return "rendering...\nHAGENT_RESULT " + json.dumps({"ok": True, "found": ["D:/r/a.0001.exr"],
                                                             "missing": []})


class FakeMgr:
    def __init__(self):
        self.started = []

    def start(self, command, **kw):
        j = FakeJob(command, kw)
        self.started.append(j)
        return j

    def stop(self, jid):
        return True


def _rop_ctx(tmp_path):
    def snap(code):
        a = _prelude_args(code)
        os.makedirs(a["dest_dir"], exist_ok=True)
        f = os.path.join(a["dest_dir"], a["file_name"])
        Path(f).write_bytes(b"hip")
        return {"file": f, "size": 3, "hip_path": "D:/proj/shot.hip", "hip_name": "D:/proj/shot.hip",
                "version": "20.5.410", "method": "saveAsBackup"}
    prep = {"mode": "render", "button": "", "type": "karma", "frame_range": [1.0, 2.0, 1.0],
            "n_frames": 2, "outputs": {"picture": ["D:/r/a.0001.exr", "D:/r/a.0002.exr"]},
            "version": "20.5.410", "hip_path": "D:/proj/shot.hip", "env": {"JOB": "D:/proj", "HIP": "D:/proj"}}
    return FakeCtx(tmp_path, {"saveAsBackup": snap, "_ROP_MARK_": None, "output_parms": prep})


def test_run_rop_background_uses_hython(tmp_path, monkeypatch):
    mgr = FakeMgr()
    hooked = []
    monkeypatch.setattr(bg_jobs, "manager", lambda: mgr)
    monkeypatch.setattr(bg_jobs, "hython_env", lambda v: ({"PATH": "x", "HFS": "H"}, "C:/H/bin/hython.exe"))
    monkeypatch.setattr(bg_jobs, "notify_on_done", lambda ctx, job, hint="": hooked.append(hint))
    ctx = _rop_ctx(tmp_path)
    res = hx.handle(ctx, "run_rop", {"node_path": EVIL, "frame_range": [1, 2]})
    assert res["success"], res
    assert res["job_id"] == "job1"
    job = mgr.started[0]
    assert job.command.startswith('"C:/H/bin/hython.exe"')
    assert job.kw["env"]["HFS"] == "H" and job.kw["env"]["JOB"] == "D:/proj"
    cfg_path = job.command.split('"')[-2]
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    assert cfg["node_path"] == EVIL
    assert cfg["orig_hip"] == "D:/proj/shot.hip"
    assert Path(cfg["snapshot"]).is_file()
    assert "rop_snapshots" in cfg["snapshot"]
    assert hooked and "a.0001.exr" in hooked[0] and "read_image" in hooked[0]
    # 快照与准备都经 app_houdini_python
    assert ctx.calls[0]["args"]["frame_range"] == [1.0, 2.0]
    assert any("saveAsBackup" in c["code"] for c in ctx.calls)


def test_run_rop_foreground(tmp_path, monkeypatch):
    mgr = FakeMgr()
    monkeypatch.setattr(bg_jobs, "manager", lambda: mgr)
    monkeypatch.setattr(bg_jobs, "hython_env", lambda v: ({}, "hython"))
    res = hx.handle(_rop_ctx(tmp_path), "run_rop", {"node_path": "/out/karma1", "background": False})
    assert res["success"], res
    assert "a.0001.exr" in res["result"]
    assert mgr.started[0].kw["timeout"] == hx.FOREGROUND_MAX


def test_run_rop_no_hython(tmp_path, monkeypatch):
    monkeypatch.setattr(bg_jobs, "manager", lambda: FakeMgr())
    monkeypatch.setattr(bg_jobs, "hython_env", lambda v: ({}, ""))
    res = hx.handle(_rop_ctx(tmp_path), "run_rop", {"node_path": "/out/karma1"})
    assert not res["success"] and "hython" in res["error"]


def test_run_rop_bad_node(tmp_path):
    ctx = FakeCtx(tmp_path, {"output_parms": {"error": "节点不存在: /out/x"}})
    res = hx.handle(ctx, "run_rop", {"node_path": "/out/x"})
    assert not res["success"] and "不存在" in res["error"]
