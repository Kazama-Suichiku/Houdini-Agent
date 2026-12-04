# -*- coding: utf-8 -*-
"""Agent 连着的 Houdini / UE 进程的内存保护。

两次整机卡死（2026-12-03 hython 73~97 GB、2026-12-04 houdini.exe 95 GB）都是 Agent 驱动的 Houdini 在前台
cook / 执行 Python 时把系统可提交内存吃光：桌面窗口管理器分配失败崩溃，电脑卡死只能强制重启，所有程序的未保存内容全丢。
后台任务的内存保护（bg_jobs）管不到这种前台进程。

做法：每个连着 Agent 的 Houdini / UE 进程放进一个 Windows 作业对象，每秒把它的提交上限设成
「它现在已用 + 系统剩余可提交 − RESERVE_GB」。平时不碍事；它要把系统最后 RESERVE_GB 也吃掉时，
分配在它自己的进程里失败（Houdini / UE 报内存不足或崩溃并留下崩溃恢复文件），电脑本身不会卡死。
碰到上限时通知 Agent（经 app_enqueue_feedback）并记 agent_events。

上限是最后一道闸，撞上就是崩溃。在那之前先软处理（剩余低于 SOFT_GB）：让 UE 回收一次已经没人引用的对象
（UE 在一次操作里攒下的旧着色器、导入中间数据常有几个 GB），并提醒 Agent 先保存、停下大操作、请用户关掉
不用的程序。2026-12-04 森林场景两次崩溃前都没有这一步：UE 一路涨到撞上限才知道。
"""

from __future__ import annotations

import json
import threading
import time
from typing import Callable, Dict, List

from houdini_agent.utils import sysmem

RESERVE_GB = 4.0          # 留给系统（桌面窗口管理器、其它程序）的可提交内存
SOFT_GB = 12.0            # 剩余低于它：UE 回收一次内存，提醒保存（离上限还有 SOFT_GB − RESERVE_GB）
SOFT_EVERY = 120.0        # 软处理的最短间隔（秒）
TICK = 1.0
RESCAN = 10.0             # 多久重新找一次 Houdini / UE 进程
NEAR_CAP_GB = 0.5         # 离上限这么近算「碰到上限」

_lock = threading.Lock()
_listeners: List[Callable[[str], None]] = []
_thread = None


class _Guard:
    def __init__(self, pid: int, label: str, port: int = 0):
        self.pid, self.label, self.port = pid, label, port
        self.job = sysmem.ProcessJob()
        self.ok = self.job.assign_pid(pid)
        self.capped_at = 0.0
        self.softened_at = 0.0
        self.trimming = False

    def update(self, free_gb: float) -> None:
        used = (self.job.memory() or 0) / sysmem.GB
        allowance = max(free_gb - RESERVE_GB, 0.25)
        self.job.set_limit_gb(used + allowance)
        now = time.time()
        if free_gb - RESERVE_GB < NEAR_CAP_GB:
            if now - self.capped_at > 60:
                self.capped_at = now
                _fire("memguard_cap",
                      "[内存保护] 系统可提交内存只剩 %.1f GB，%s（pid %d）已用 %.1f GB：它再申请内存会被拒绝"
                      "（报内存不足或崩溃，会留下崩溃恢复文件），免得整台电脑卡死。正在做的操作可能失败——"
                      "别再整体重算 / 全量 cook 这么大的数据，分块处理或先降规模（少实例、低分辨率），并先保存场景。"
                      % (free_gb, self.label, self.pid, used), pid=self.pid, used_gb=round(used, 1), free_gb=round(free_gb, 1))
        elif free_gb < SOFT_GB and now - self.softened_at > SOFT_EVERY:
            self.softened_at = now
            if self.port and not self.trimming:   # UE 可能正忙（请求要排队）：单独线程，不耽误每秒的上限更新
                self.trimming = True
                threading.Thread(target=self.trim, name="memguard-trim", daemon=True).start()
            _fire("memguard_low",
                  "[内存保护] 系统可提交内存只剩 %.1f GB（%s 已用 %.1f GB），再少 %.1f GB 它就会被拒绝分配而崩溃。%s"
                  "现在先保存（UE 用 ue_save，Houdini 保存 hip），暂停加载大关卡 / 批量导入 / 重编材质这类重操作，"
                  "并告诉用户关掉不用的程序（浏览器、其它 DCC、构建任务）腾出内存后再继续。"
                  % (free_gb, self.label, used, free_gb - RESERVE_GB,
                     "已请 UE 回收一次没人引用的对象。" if self.port else ""),
                  pid=self.pid, used_gb=round(used, 1), free_gb=round(free_gb, 1))

    def trim(self) -> None:
        """让 UE 回收一次内存（Houdini 没有不丢数据的回收手段）。"""
        try:
            from houdini_agent.plugins.unreal.client import BridgeClient
            BridgeClient(port=self.port).request("execute_tool", {"name": "trim_memory", "args": {}}, timeout=60.0)
        except Exception:
            pass
        finally:
            self.trimming = False


def _fire(kind: str, text: str, **fields) -> None:
    try:
        from houdini_agent.utils.agent_events import log_event
        log_event(kind, **fields)
    except Exception:
        pass
    for fn in list(_listeners):
        try:
            fn(text)
        except Exception:
            pass


def _targets() -> Dict[int, tuple]:
    """登记过的 Houdini Bridge 与 UE Bridge 的进程 → (名称, UE Bridge 端口)（只读登记文件，不发网络请求）。"""
    out: Dict[int, tuple] = {}
    try:
        from houdini_agent.bridge.client import bridges_dir
        d = bridges_dir()
        for f in d.glob("*.json") if d.is_dir() else []:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if data.get("pid"):
                    out[int(data["pid"])] = ("Houdini", 0)
            except Exception:
                continue
    except Exception:
        pass
    try:
        from houdini_agent.plugins.unreal import client as ue
        for reg in ue.registrations():
            if reg.get("pid"):
                out[int(reg["pid"])] = ("UE 编辑器", int(reg.get("port") or 0))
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
                for pid, (label, port) in want.items():
                    if pid not in guards and _alive(pid):
                        g = _Guard(pid, label, port)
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
