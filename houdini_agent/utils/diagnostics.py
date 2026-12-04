# -*- coding: utf-8 -*-
"""开发者诊断：线程现场导出、界面卡顿看门狗。文件写在 <数据目录>/diagnostics/。"""

import os
import sys
import threading
import time
import traceback
from pathlib import Path

from houdini_agent.utils.app_dirs import data_root

KEEP_FILES = 30          # diagnostics/ 下每类文件最多留几个
FREEZE_SECONDS = 4.0     # 界面线程这么久没响应就记一次现场


def diag_dir() -> Path:
    d = data_root() / "diagnostics"
    d.mkdir(parents=True, exist_ok=True)
    return d


def thread_stacks(title="") -> str:
    """所有 Python 线程当前的调用栈（界面线程排第一）。"""
    names = {t.ident: t for t in threading.enumerate()}
    main_id = threading.main_thread().ident
    frames = sys._current_frames()
    order = sorted(frames, key=lambda i: (i != main_id, getattr(names.get(i), "name", "")))
    out = [("%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), title)).rstrip(), ""]
    for ident in order:
        t = names.get(ident)
        name = t.name if t else "?"
        tag = "  ← 界面线程" if ident == main_id else ("  (daemon)" if t is not None and t.daemon else "")
        out.append("── %s [%s]%s" % (name, ident, tag))
        out.extend(line.rstrip("\n") for line in traceback.format_stack(frames[ident]))
        out.append("")
    return "\n".join(out)


def write_dump(prefix, title="") -> Path:
    """把线程现场写进 diagnostics/<prefix>_<时间>.txt，旧文件只留 KEEP_FILES 个。"""
    d = diag_dir()
    p = d / ("%s_%s.txt" % (prefix, time.strftime("%Y%m%d_%H%M%S")))
    p.write_text(thread_stacks(title), encoding="utf-8")
    old = sorted(d.glob(prefix + "_*.txt"))[:-KEEP_FILES]
    for f in old:
        try:
            f.unlink()
        except OSError:
            pass
    return p


def tail(path, lines=40) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 64 * 1024))
            text = f.read().decode("utf-8", "replace")
        return "\n".join(text.splitlines()[-lines:])
    except OSError:
        return ""


class FreezeWatchdog:
    """界面线程心跳（QTimer）停了 FREEZE_SECONDS 秒，就从后台线程把所有线程的调用栈写进
    diagnostics/freeze_*.txt：卡住的那一刻界面线程在执行哪一行，事后直接能看到。每次卡顿只记一份。"""

    def __init__(self, on_freeze=None):
        from PySide6.QtCore import QTimer
        self._beat = time.monotonic()
        self._dumped = False
        self._on_freeze = on_freeze
        self._timer = QTimer()
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        threading.Thread(target=self._watch, name="freeze-watchdog", daemon=True).start()

    def _tick(self):
        self._beat = time.monotonic()
        self._dumped = False

    def stop(self):
        self._stopped = True
        self._timer.stop()

    def _watch(self):
        while not getattr(self, "_stopped", False):
            time.sleep(1.0)
            if getattr(self, "_stopped", False):
                return
            stalled = time.monotonic() - self._beat
            if stalled >= FREEZE_SECONDS and not self._dumped:
                self._dumped = True
                try:
                    p = write_dump("freeze", "界面线程 %.1f 秒没有响应" % stalled)
                    if self._on_freeze:
                        self._on_freeze(p)
                except Exception as e:
                    print("[watchdog] dump failed:", e)
