# -*- coding: utf-8 -*-
"""系统内存：可提交内存余量，以及给子进程树记账 / 设上限 / 整树终止的 Windows 作业对象。
只依赖标准库（UE 里的 Bridge 也用它）。非 Windows 上都是空操作。"""

from __future__ import annotations

import sys

GB = 2 ** 30


def _status():
    if sys.platform != "win32":
        return None
    import ctypes

    class _MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = _MS()
    m.dwLength = ctypes.sizeof(_MS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return m


def free_commit_gb():
    """系统还能提交的内存，GB；拿不到时返回 None。
    = 当前提交上限的余量 + 页面文件还能自动扩大的部分。它见底时 Windows 会让桌面窗口管理器等进程分配失败崩溃、整机卡死。
    不能只看当前上限：页面文件设了最大值（或由系统管理）时，Windows 在快满时会自动扩大它；
    只看当前上限，内存保护会抢在扩大之前把 Houdini / UE 卡死（2026-12-04 森林场景两次崩溃就是这样：
    页面文件 16 GB 可扩到 64 GB，C 盘空 400 GB，物理内存还空 14 GB，UE 却被按 78 GB 的当前上限拒绝分配）。"""
    m = _status()
    if not m:
        return None
    return m.ullAvailPageFile / GB + _pagefile_growth_gb(m.ullTotalPhys / GB)


_growth_cache = [0.0, 0.0]   # (算出的时间, GB)


def _pagefile_growth_gb(ram_gb: float) -> float:
    """页面文件还能自动扩大多少 GB（按注册表里的最大值，扣掉现有大小，受所在盘剩余空间限制）。30 秒缓存。"""
    import time
    now = time.time()
    if now - _growth_cache[0] < 30.0:
        return _growth_cache[1]
    try:
        gb = sum(_growth_of(entry, ram_gb) for entry in _paging_files())
    except Exception:
        gb = 0.0
    _growth_cache[0], _growth_cache[1] = now, gb
    return gb


def _paging_files():
    if sys.platform != "win32":
        return []
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management") as k:
        val, _ = winreg.QueryValueEx(k, "PagingFiles")
    return [v for v in (val if isinstance(val, list) else [val]) if v and v.strip()]


def _growth_of(entry: str, ram_gb: float) -> float:
    """一条 PagingFiles 设置（"C:\\pagefile.sys 16384 65536"、"C:\\pagefile.sys 0 0"、"?:\\pagefile.sys"）还能扩大多少 GB。"""
    import os
    import shutil
    parts = entry.split()
    path = parts[0]
    if path.startswith("?:"):                        # 自动管理所有驱动器：放在系统盘
        path = os.environ.get("SystemDrive", "C:") + path[2:]
    drive = os.path.splitdrive(path)[0] + "\\"
    usage = shutil.disk_usage(drive)
    nums = [int(x) for x in parts[1:3] if x.isdigit()]
    if len(nums) == 2 and nums[1] > 0:
        max_gb = nums[1] / 1024.0
    else:                                            # 系统管理：最大 = max(3×内存, 4 GB)，且不超过所在盘的 1/8
        max_gb = min(max(3 * ram_gb, 4.0), usage.total / GB / 8)
    try:
        cur_gb = os.stat(path).st_size / GB
    except OSError:
        cur_gb = (nums[0] / 1024.0) if nums else 0.0
    room = max_gb - cur_gb
    return max(0.0, min(room, usage.free / GB - 2.0))   # 留 2 GB 盘空间


def total_phys_gb():
    m = _status()
    return m.ullTotalPhys / GB if m else None


class ProcessJob:
    """Windows 作业对象：放进去的进程连同之后它启动的子进程都在里面。
    memory() 是整棵进程树已提交的内存，terminate() 整树终止，limit_gb 是整棵树的提交上限（超了分配失败）。
    不设“句柄关闭即终止”：Agent 退出时后台任务照常跑完。"""

    def __init__(self, limit_gb=None):
        self._h = None
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                wintypes.DWORD, ctypes.c_void_p]
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k, self._ct = k, ctypes
        self._h = k.CreateJobObjectW(None, None)
        if self._h and limit_gb:
            self._set_limit(int(limit_gb * GB))

    def _set_limit(self, nbytes):
        ct = self._ct

        class _Basic(ct.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ct.c_int64), ("PerJobUserTimeLimit", ct.c_int64),
                        ("LimitFlags", ct.c_uint32), ("MinimumWorkingSetSize", ct.c_size_t),
                        ("MaximumWorkingSetSize", ct.c_size_t), ("ActiveProcessLimit", ct.c_uint32),
                        ("Affinity", ct.c_size_t), ("PriorityClass", ct.c_uint32), ("SchedulingClass", ct.c_uint32)]

        class _Ext(ct.Structure):
            _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", ct.c_uint64 * 6),
                        ("ProcessMemoryLimit", ct.c_size_t), ("JobMemoryLimit", ct.c_size_t),
                        ("PeakProcessMemoryUsed", ct.c_size_t), ("PeakJobMemoryUsed", ct.c_size_t)]
        info = _Ext()
        info.BasicLimitInformation.LimitFlags = 0x200          # JOB_OBJECT_LIMIT_JOB_MEMORY
        info.JobMemoryLimit = nbytes
        self._k.SetInformationJobObject(self._h, 9, ct.byref(info), ct.sizeof(info))   # ExtendedLimitInformation

    def assign(self, proc) -> bool:
        """把 subprocess.Popen 启动的进程放进来（尽量在 Popen 之后立刻调，之后它再启动的子进程自动在里面）。"""
        handle = getattr(proc, "_handle", None)
        return bool(self._h and handle and self._k.AssignProcessToJobObject(self._h, int(handle)))

    def assign_pid(self, pid: int) -> bool:
        """把一个已经在运行的进程（如用户开的 Houdini / UE）放进来；之后它启动的子进程也在里面。"""
        if not self._h:
            return False
        from ctypes import wintypes
        self._k.OpenProcess.restype = wintypes.HANDLE
        self._k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        h = self._k.OpenProcess(0x0100 | 0x0001, False, int(pid))      # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if not h:
            return False
        try:
            return bool(self._k.AssignProcessToJobObject(self._h, h))
        finally:
            self._k.CloseHandle(h)

    def set_limit_gb(self, gb: float) -> None:
        """改整棵进程树的提交上限（超了的分配在那个进程里失败）。"""
        if self._h:
            self._set_limit(int(gb * GB))

    def memory(self):
        """整棵进程树当前已提交的内存，字节；拿不到时 None。"""
        if not self._h:
            return None
        ct = self._ct

        class _Usage(ct.Structure):
            _fields_ = [("JobMemory", ct.c_uint64), ("PeakJobMemoryUsed", ct.c_uint64)]
        u = _Usage()
        if not self._k.QueryInformationJobObject(self._h, 28, ct.byref(u), ct.sizeof(u), None):  # MemoryUsageInformation
            return None
        return int(u.JobMemory)

    def terminate(self) -> bool:
        return bool(self._h and self._k.TerminateJobObject(self._h, 1))

    def close(self):
        if self._h:
            self._k.CloseHandle(self._h)
            self._h = None
