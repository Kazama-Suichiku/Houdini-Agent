# -*- coding: utf-8 -*-
"""App 内部受信代码执行（在 Houdini 进程主线程里跑）。

与 execute_python 工具的区别：
- execute_python 是【模型】写的代码，过 permissions.classify_python 黑名单；
- app_exec 是【App 自己】写死的模板代码（检查点存档、ROP 准备、窗口截图、
  HDA 导出等），需要 hou.hipFile.saveAsBackup / load / Qt grab 这类被模型侧
  黑名单拦住的 API。模型无法直接构造 app_exec 请求（不在工具表里）。

约定：代码可以 print（收集为 stdout），也可以给全局变量 `_result` 赋值
（必须 JSON 可序列化），返回 {"success", "stdout", "value", "error"}。
调用方负责保证在主线程（bridge 用 _main_thread，嵌入模式走 Qt 主线程槽）。
"""

import io
import json
import sys
import traceback


def run(code, undo_label=""):
    buf = io.StringIO()
    g = {"__name__": "__hagent_app_exec__", "_result": None}
    old_out, old_err = sys.stdout, sys.stderr
    grouped = False
    hou = None
    try:
        import hou  # noqa: F401
        g["hou"] = hou
    except Exception:
        hou = None
    try:
        if undo_label and hou is not None:
            try:
                hou.undos.beginGroup(undo_label)
                grouped = True
            except Exception:
                grouped = False
        sys.stdout = sys.stderr = buf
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
        if grouped:
            try:
                hou.undos.endGroup()
            except Exception:
                pass
