# -*- coding: utf-8 -*-
"""Agent 连着的 Houdini / UE 进程的内存保护。

两次整机卡死（2026-12-03 hython 73~97 GB、2026-12-04 houdini.exe 95 GB）都是 Agent 驱动的 Houdini 在前台
cook / 执行 Python 时把系统可提交内存吃光：桌面窗口管理器分配失败崩溃，电脑卡死只能强制重启，所有程序的未保存内容全丢。
后台任务的内存保护（bg_jobs）管不到这种前台进程。

做法：每个连着 Agent 的 Houdini / UE 进程放进一个 Windows 作业对象，每秒把它的提交上限设成
「它现在已用 + 系统剩余可提交 − RESERVE_GB」。平时不碍事；它要把系统最后 RESERVE_GB 也吃掉时，
分配在它自己的进程里失败（Houdini / UE 报内存不足或崩溃并留下崩溃恢复文件），电脑本身不会卡死。
碰到上限时通知 Agent（经 app_enqueue_feedback）并记 agent_events。
"""

from __future__ import annotations

import json
import threading
import time
from typing import Callable, Dict, List

from houdini_agent.utils import sysmem

RESERVE_GB = 4.0          # 留给系统（桌面窗口管理器、其它程序）的可提交内存
TICK = 1.0
RESCAN = 10.0             # 多久重新找一次 Houdini / UE 进程
NEAR_CAP_GB = 0.5         # 离上限这么近算「碰到上限」

_lock = threading.Lock()
_listeners: List[Callable[[str], None]] = []
_thread = None


class _Guard:
    def __init__(self, pid: int, label: str):
        self.pid, self.label = pid, label
        self.job = sysmem.ProcessJob()
        self.ok = self.job.assign_pid(pid)
        self.capped_at = 0.0

    def update(self, free_gb: float) -> None:
        used = (self.job.memory() or 0) / sysmem.GB
        allowance = max(free_gb - RESERVE_GB, 0.25)
        self.job.set_limit_gb(used + allowance)
        if free_gb - RESERVE_GB < NEAR_CAP_GB and time.time() - self.capped_at > 60:
            self.capped_at = time.time()
            _fire("[内存保护] 系统可提交内存只剩 %.1f GB，%s（pid %d）已用 %.1f GB：它再申请内存会被拒绝"
                  "（报内存不足或崩溃，会留下崩溃恢复文件），免得整台电脑卡死。正在做的操作可能失败——"
                  "别再整体重算 / 全量 cook 这么大的数据，分块处理或先降规模（少实例、低分辨率），并先保存场景。"
                  % (free_gb, self.label, self.pid, used), pid=self.pid, used_gb=round(used, 1), free_gb=round(free_gb, 1))


def _fire(text: str, **fields) -> None:
    try:
        from houdini_agent.utils.agent_events import log_event
        log_event("memguard_cap", **fields)
    except Exception:
        pass
    for fn in list(_listeners):
        try:
            fn(text)
        except Exception:
            pass


def _targets() -> Dict[int, str]:
    """登记过的 Houdini Bridge 与 UE Bridge 的进程（只读登记文件，不发网络请求）。"""
    out: Dict[int, str] = {}
    try:
        from houdini_agent.bridge.client import bridges_dir
        d = bridges_dir()
        for f in d.glob("*.json") if d.is_dir() else []:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if data.get("pid"):
                    out[int(data["pid"])] = "Houdini"
            except Exception:
                continue
    except Exception:
        pass
    try:
        from houdini_agent.plugins.unreal import client as ue
        for reg in ue.registrations():
            if reg.get("pid"):
                out[int(reg["pid"])] = "UE 编辑器"
    except Exception:
        pass
    return out


def _alive(pid: int) -> bool:
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259           # STILL_ACTIVE


def _loop() -> None:
    guards: Dict[int, _Guard] = {}
    last_scan = 0.0
    while True:
        try:
            if time.time() - last_scan > RESCAN:
                last_scan = time.time()
                want = _targets()
                for pid in list(guards):
                    if pid not in want or not _alive(pid):
                        guards.pop(pid).job.close()
                for pid, label in want.items():
                    if pid not in guards and _alive(pid):
                        g = _Guard(pid, label)
                        if g.ok:
                            guards[pid] = g
                        else:
                            g.job.close()
            free = sysmem.free_commit_gb()
            if free is not None:
                for g in guards.values():
                    g.update(free)
        except Exception:
            pass
        time.sleep(TICK)


def start(on_cap: Callable[[str], None] = None) -> None:
    """启动守护线程（重复调用只加监听）。on_cap(text)：碰到上限时的通知。"""
    global _thread
    import sys
    if on_cap is not None:
        _listeners.append(on_cap)
    if sys.platform != "win32":
        return
    with _lock:
        if _thread is None:
            _thread = threading.Thread(target=_loop, name="memguard", daemon=True)
            _thread.start()
