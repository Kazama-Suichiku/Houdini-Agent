# -*- coding: utf-8 -*-
"""后台命令开始 / 结束都通知订阅者（任务页据此刷新），停止后状态为 stopped。"""
import sys
import time

from houdini_agent.core.app_tools.bg_jobs import JobManager


def _until(cond, timeout=20):
    """结束通知在任务标记完成之后才发出，wait() 返回时可能还没到。"""
    t_end = time.time() + timeout
    while not cond() and time.time() < t_end:
        time.sleep(0.01)
    return cond()


def test_listeners_fire_on_start_and_end_and_stop():
    m = JobManager()
    hits = []
    m.subscribe(lambda: hits.append(time.time()))
    py = '"%s"' % sys.executable
    j = m.start(py + ' -c "print(1)"', label="quick")
    assert j.wait(20) and _until(lambda: len(hits) >= 2)          # 开始 + 结束
    j2 = m.start(py + ' -c "import time; time.sleep(30)"', label="slow")
    n = len(hits)
    assert m.stop(j2.id) and j2.wait(20)
    assert j2.status() == "stopped" and _until(lambda: len(hits) > n)
