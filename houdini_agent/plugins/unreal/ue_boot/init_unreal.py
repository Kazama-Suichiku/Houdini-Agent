# -*- coding: utf-8 -*-
"""Houdini Agent 的 UE 启动脚本：UE 启动时从 UE_PYTHONPATH 找到并执行它，启动本机 Bridge。

- 只在编辑器里启动；命令行 commandlet（-run=…，如烘焙 / 打包）与 -game 不启动
- HAGENT_UE_BRIDGE=0 可关闭
"""
import os
import sys


def _start():
    if os.environ.get("HAGENT_UE_BRIDGE", "1") == "0":
        return
    import unreal
    cmd = (unreal.SystemLibrary.get_command_line() or "").lower()
    if "-run=" in cmd or " -game" in cmd or "-server" in cmd:
        return
    try:
        here = os.path.abspath(__file__)
    except NameError:                      # 以 exec 方式执行时没有 __file__
        import inspect
        here = os.path.abspath(inspect.currentframe().f_code.co_filename)
    root = os.environ.get("HAGENT_REPO") or os.path.abspath(os.path.join(os.path.dirname(here), "..", "..", "..", ".."))
    if root not in sys.path:
        sys.path.insert(0, root)
    from houdini_agent.plugins.unreal import server
    server.start()


try:
    _start()
except Exception as exc:  # 启动失败只记日志，不影响编辑器
    try:
        import unreal
        unreal.log_warning("[Houdini Agent] UE bridge failed to start: %r" % (exc,))
    except Exception:
        pass
