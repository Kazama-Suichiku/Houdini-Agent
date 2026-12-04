# -*- coding: utf-8 -*-
"""连着的 Houdini / UE 进程的内存保护：上限 = 已用 + 系统剩余 − 保留；快到上限前先软处理（UE 回收、提醒保存），
碰到上限时通知一次。系统剩余要算上页面文件还能自动扩大的部分。"""
import os
import shutil
import sys
import time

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
    g.softened_at = 1e18                                 # 这个用例只测上限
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


def test_soft_tier_trims_ue_and_warns_before_the_cap(monkeypatch):
    monkeypatch.setattr(sysmem, "ProcessJob", FakeJob)
    got, trims = [], []
    monkeypatch.setattr(memguard, "_listeners", [got.append])
    monkeypatch.setattr(memguard._Guard, "trim", lambda self: trims.append(self.port))
    ue = memguard._Guard(42, "UE 编辑器", port=45300)
    ue.update(free_gb=memguard.SOFT_GB + 1)              # 宽裕：什么都不做
    assert not got and not trims
    ue.update(free_gb=memguard.SOFT_GB - 2)              # 吃紧但离上限还远：回收 + 提醒保存
    for _ in range(50):
        if trims:
            break
        time.sleep(0.02)
    assert trims == [45300] and len(got) == 1 and "ue_save" in got[0] and "回收" in got[0]
    assert ue.job.limit == pytest.approx(30 + memguard.SOFT_GB - 2 - memguard.RESERVE_GB)
    ue.update(free_gb=memguard.SOFT_GB - 3)              # 两分钟内不重复
    assert len(got) == 1
    hou = memguard._Guard(7, "Houdini")                  # Houdini 没有端口：只提醒
    hou.update(free_gb=memguard.SOFT_GB - 2)
    assert len(got) == 2 and "回收" not in got[1]


def test_free_commit_counts_pagefile_growth(monkeypatch, tmp_path):
    from types import SimpleNamespace
    pf = tmp_path / "pagefile.sys"
    pf.write_bytes(b"")
    monkeypatch.setattr(shutil, "disk_usage", lambda d: SimpleNamespace(total=1000 * sysmem.GB, free=400 * sysmem.GB))
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: SimpleNamespace(st_size=16 * sysmem.GB))
    # 设了最大值：16 GB 可扩到 64 GB → 还能扩 48 GB
    assert sysmem._growth_of(str(pf) + " 16384 65536", ram_gb=61) == pytest.approx(48)
    # 固定大小：不能扩
    assert sysmem._growth_of(str(pf) + " 16384 16384", ram_gb=61) == 0
    # 系统管理：max(3×内存, 4 GB)，不超过盘的 1/8（125 GB）
    assert sysmem._growth_of(str(pf) + " 0 0", ram_gb=61) == pytest.approx(125 - 16)
    assert sysmem._growth_of(str(pf), ram_gb=8) == pytest.approx(24 - 16)
    # 受盘剩余空间限制（留 2 GB）
    monkeypatch.setattr(shutil, "disk_usage", lambda d: SimpleNamespace(total=1000 * sysmem.GB, free=10 * sysmem.GB))
    assert sysmem._growth_of(str(pf) + " 16384 65536", ram_gb=61) == pytest.approx(8)
