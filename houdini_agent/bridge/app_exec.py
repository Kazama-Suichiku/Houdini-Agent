# -*- coding: utf-8 -*-
"""App 内部受信代码执行（在 Houdini 进程主线程里跑）。

与 execute_python 工具的区别：
- execute_python 是【模型】写的代码，过 permissions.classify_python 黑名单；
- app_exec 是【App 自己】写死的模板代码（检查点存档、ROP 准备、窗口截图、
  HDA 导出等），需要 hou.hipFile.saveAsBackup / load / Qt grab 这类被模型侧
  黑名单拦住的 API。模型无法直接构造 app_exec 请求（不在工具表里）。

约定：代码可以 print（收集为 stdout），也可以给全局变量 `_result` 赋值
（必须 JSON 可序列化），返回 {"success", "stdout", "value", "error"}。
调用方负责保证在主线程（bridge 用 _main_thread）。
"""

import io
import json
import sys
import traceback


def undo_group(hou, label):
    """Houdini 的撤销组。H21 只有上下文管理器 hou.undos.group（没有 beginGroup/endGroup）；
    取不到时退化为空上下文，不影响执行。"""
    import contextlib
    if hou is None or not label:
        return contextlib.nullcontext()
    try:
        return hou.undos.group(label)
    except Exception:
        return contextlib.nullcontext()


def run(code, undo_label=""):
    buf = io.StringIO()
    g = {"__name__": "__hagent_app_exec__", "_result": None}
    old_out, old_err = sys.stdout, sys.stderr
    hou = None
    try:
        import hou  # noqa: F401
        g["hou"] = hou
    except Exception:
        hou = None
    try:
        sys.stdout = sys.stderr = buf
        with undo_group(hou, undo_label):
            exec(compile(code, "<hagent-app-exec>", "exec"), g)
        val = g.get("_result")
        try:
            json.dumps(val)
        except Exception:
            val = repr(val)
        return {"success": True, "stdout": buf.getvalue()[-20000:], "value": val, "error": ""}
    except Exception as exc:
        return {"success": False, "stdout": buf.getvalue()[-20000:], "value": None,
                "error": "%s: %s\n%s" % (type(exc).__name__, exc,
                                         traceback.format_exc()[-4000:])}
    finally:
        sys.stdout, sys.stderr = old_out, old_err
