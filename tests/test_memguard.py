# -*- coding: utf-8 -*-
"""连着的 Houdini / UE 进程的内存保护：上限 = 已用 + 系统剩余 − 保留；碰到上限时通知一次。"""
import sys

import pytest

from houdini_agent.utils import memguard, sysmem


class FakeJob:
    def __init__(self, *a, **k):
        self.limit = None
        self.used = 30 * sysmem.GB

    def assign_pid(self, pid):
        return True

    def memory(self):
        return self.used

    def set_limit_gb(self, gb):
        self.limit = gb

    def close(self):
        pass


def test_limit_follows_free_memory_and_notifies_once(monkeypatch):
    monkeypatch.setattr(sysmem, "ProcessJob", FakeJob)
    got = []
    monkeypatch.setattr(memguard, "_listeners", [got.append])
    g = memguard._Guard(1234, "Houdini")
    g.update(free_gb=20.0)
    assert g.job.limit == pytest.approx(30 + 20 - memguard.RESERVE_GB) and not got
    g.update(free_gb=memguard.RESERVE_GB + 0.2)          # 快碰到上限
    assert g.job.limit == pytest.approx(30 + 0.25) and len(got) == 1 and "Houdini" in got[0] and "1234" in got[0]
    g.update(free_gb=memguard.RESERVE_GB)                # 一分钟内不重复通知
    assert len(got) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 作业对象")
def test_job_caps_an_already_running_process():
    import subprocess
    child = ("import sys\na = bytearray(256 * 1024**2)\nprint('ready', flush=True)\nsys.stdin.readline()\n"
             "try:\n    b = bytearray(1024**3)\n    print('ok', flush=True)\nexcept MemoryError:\n    print('refused', flush=True)\n")
    p = subprocess.Popen([sys.executable, "-c", child], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        job = sysmem.ProcessJob()
        assert job.assign_pid(p.pid)
        used = job.memory() / sysmem.GB
        assert used > 0.25
        job.set_limit_gb(used + 0.3)
        p.stdin.write("\n")
        p.stdin.flush()
        assert p.stdout.readline().strip() == "refused"
    finally:
        p.wait(timeout=30)
        job.close()
