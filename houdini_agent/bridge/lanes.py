# -*- coding: utf-8 -*-
"""App 侧按 Houdini 实例（Bridge 地址）排队。

Bridge 一次只处理一个请求，并发打进去的会收到 busy。同一个 App 里多个会话同时运行时，
它们的 Bridge 请求在这里按实例排队：等前一个做完再发，而不是收到 busy 就失败。
不同 Houdini 实例（不同端口）互不影响。

- 可重入（RLock）：工具派发时先拿住通道再做检查 + 执行，里面的 BridgeClient.request
  在同一线程里再拿一次不会卡住。
- 主线程（界面点的撤销 / 保留等）从不排队等待：拿不到立即报忙，界面不会被别的会话卡住。
- ping / stop 由 Bridge 的 socket 线程直接回答，不走这里（停止必须随时能发出去）。
"""

import threading
import time
from contextlib import contextmanager

_guard = threading.Lock()
_locks = {}


class LaneWaitTimeout(RuntimeError):
    """排队等太久（另一个会话的请求一直没做完）。"""


class LaneStopped(RuntimeError):
    """排队期间用户停止了本会话。"""


def _lock_for(host, port):
    key = (str(host or ""), int(port or 0))
    with _guard:
        lk = _locks.get(key)
        if lk is None:
            lk = _locks[key] = threading.RLock()
        return lk


@contextmanager
def hold(host, port, timeout=None, should_stop=None):
    """拿住这个 Houdini 实例的通道。timeout=None 一直等；should_stop() 为真时放弃（LaneStopped）。"""
    lk = _lock_for(host, port)
    if threading.current_thread() is threading.main_thread():
        if not lk.acquire(blocking=False):
            raise LaneWaitTimeout("另一个会话正在使用这个 Houdini，请稍后再试")
    else:
        deadline = None if timeout is None else time.monotonic() + float(timeout)
        while not lk.acquire(timeout=0.25):
            if should_stop is not None and should_stop():
                raise LaneStopped("stopped")
            if deadline is not None and time.monotonic() >= deadline:
                raise LaneWaitTimeout("另一个会话占用这个 Houdini 太久（排队 %.0f 秒），本次请求未发出"
                                      % float(timeout))
    try:
        yield
    finally:
        lk.release()


def is_held(host, port):
    """测试 / 诊断用：通道此刻是否被占。"""
    lk = _lock_for(host, port)
    if lk.acquire(blocking=False):
        lk.release()
        return False
    return True
