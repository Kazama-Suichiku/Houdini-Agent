# -*- coding: utf-8 -*-
"""后台任务内存保护：作业对象给整棵进程树记账、设上限、整树终止；可提交内存见底时终止占得最多的任务；
内存不够时不启动新的后台任务。用真实子进程（shell → python 孙进程）测。"""
import sys
import time

import pytest

from houdini_agent.core.app_tools import bg_jobs
from houdini_agent.utils import sysmem

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="作业对象只在 Windows 上")

# 分配 n MB 后一直挂着（孙进程：shell 启动的 python）
HOLD = '"%s" -c "import time; b = bytearray(%d * 2**20); print(\'held\', flush=True); time.sleep(60)"'


def _wait(pred, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.2)
    return False


def test_low_memory_kills_biggest_job_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(bg_jobs, "_log_dir", lambda: tmp_path)
    mgr = bg_jobs.JobManager()
    small = mgr.start(HOLD % (sys.executable, 50), label="small")
    big = mgr.start(HOLD % (sys.executable, 600), label="big")
    try:
        assert _wait(lambda: "held" in big.read_all() and "held" in small.read_all())
        assert big.memory_gb() > 0.5 and small.memory_gb() < 0.3      # 记账包含孙进程
        # 模拟可提交内存见底：监视线程终止占得最多的任务（整棵树），另一个不动
        monkeypatch.setattr(bg_jobs, "MIN_FREE_GB_WHILE_RUNNING", 10 ** 6)
        assert _wait(lambda: not big.running, 15)
        assert big.status() == "oom" and "内存保护" in big.read_all() and "内存保护" in big.oom_note
        monkeypatch.setattr(bg_jobs, "MIN_FREE_GB_WHILE_RUNNING", 0.0)
        assert small.running
    finally:
        mgr.stop(small.id)
        mgr.stop(big.id)
    assert _wait(lambda: not small.running)
    assert small.status() == "stopped"


def test_job_memory_limit_fails_allocation(tmp_path, monkeypatch):
    monkeypatch.setattr(bg_jobs, "_log_dir", lambda: tmp_path)
    monkeypatch.setattr(sysmem, "total_phys_gb", lambda: 0.4 / bg_jobs.JOB_LIMIT_OF_RAM)    # 上限 0.4 GB
    job = bg_jobs.JobManager().start(HOLD % (sys.executable, 800), label="too big")
    assert job.wait(30)
    assert job.returncode != 0 and "MemoryError" in job.read_all()


def test_refuses_to_start_when_memory_low(monkeypatch):
    monkeypatch.setattr(sysmem, "free_commit_gb", lambda: 3.0)
    r = bg_jobs.handle(None, "execute_shell", {"command": "echo hi", "run_in_background": True, "cwd": "."})
    assert not r["success"] and "内存" in r["error"]
    monkeypatch.setattr(sysmem, "free_commit_gb", lambda: 40.0)
    assert bg_jobs.memory_refusal() is None
