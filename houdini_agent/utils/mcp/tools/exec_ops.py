from __future__ import annotations

import time
from typing import Any, Optional, Dict, Tuple

try:
    import hou  # type: ignore
except Exception:
    hou = None  # type: ignore


_EXEC_FILENAME = "<execute_python>"


def _format_exec_error(exc, code):
    """execute_python 的报错：只保留用户代码里的调用栈，并点明出错的那一行。
    裸 assert / 空消息异常（AssertionError()）单看类型名毫无信息，必须带上源码行。"""
    import traceback
    tb = exc.__traceback__
    while tb is not None and tb.tb_frame.f_code.co_filename != _EXEC_FILENAME:
        tb = tb.tb_next
    lines = code.splitlines()
    loc_no = None
    t = tb
    while t is not None:
        if t.tb_frame.f_code.co_filename == _EXEC_FILENAME:
            loc_no = t.tb_lineno
        t = t.tb_next
    msg = str(exc).strip()
    head = "%s: %s" % (type(exc).__name__, msg) if msg else type(exc).__name__
    parts = [head]
    if loc_no and 0 < loc_no <= len(lines):
        src = lines[loc_no - 1].strip()
        if isinstance(exc, AssertionError) and not msg:
            parts.append("第 %d 行的断言不成立: %s" % (loc_no, src))
        else:
            parts.append("出错位置: 第 %d 行: %s" % (loc_no, src))
    if tb is not None:
        parts.append("".join(traceback.format_exception(type(exc), exc, tb)).rstrip())
    if isinstance(exc, NameError):
        parts.append("提示：之前 execute_python 里定义的变量和 import 会保留，但 Houdini 重启后清空；"
                     "这个名字当前不存在，请在这段代码里导入或重新定义它。")
    return "\n".join(parts)


class ExecOpsMixin:
    """Python execution, shell execution, file operations."""

    class _ExecInterrupt(Exception):
        """execute_python 超时或用户停止时抛出的中断异常"""
        pass

    def execute_python(self, code: str, timeout: int = 30) -> Tuple[bool, Dict[str, Any]]:
        """在 Houdini Python 环境中执行代码

        类似 Cursor 的终端功能，可以执行任意 Python 代码。

        Args:
            code: 要执行的 Python 代码
            timeout: 超时时间（秒）

        Returns:
            (success, result) 其中 result 包含:
            {
                "output": str,      # 输出内容
                "return_value": Any, # 最后一个表达式的返回值
                "error": str,       # 错误信息（如果有）
                "execution_time": float  # 执行时间（秒）
            }

        安全注意：
        - 此功能允许执行任意代码，应谨慎使用
        - 危险操作（如删除文件）需要用户确认

        ★ 超时保护（v1.4.5）：
        使用 sys.settrace 在每行 Python 代码执行前检查超时和停止标志。
        超时或用户停止时抛出 _ExecInterrupt 中断代码执行，防止卡死主线程。
        注意：对 C 扩展内部的阻塞（如 hou.node.cook）无法中断，
        但能在 C 调用返回后的下一行 Python 代码处中断。
        """
        if hou is None:
            return False, {"error": "未检测到 Houdini API"}

        if not code or not code.strip():
            return False, {"error": "代码为空"}

        import io
        import sys

        start_time = time.time()
        _stop_event = self._stop_event  # 缓存引用
        _deadline = start_time + max(timeout, 5)  # 最少 5 秒
        _check_interval = 0.5  # 每 0.5s 检查一次（避免过于频繁）
        _last_check = [start_time]  # 用列表以便在闭包中修改

        def _trace_timeout(frame, event, arg):
            """sys.settrace 回调：每行代码执行前检查超时和停止标志"""
            now = time.time()
            # 降低检查频率：距上次检查不足 _check_interval 则跳过
            if now - _last_check[0] < _check_interval:
                return _trace_timeout
            _last_check[0] = now
            # 先看超时：到时间时 Bridge 也会置停止标记（并取消 TOP cook），报超时才准确
            if now > _deadline:
                raise ExecOpsMixin._ExecInterrupt(
                    f"代码执行超时（{timeout}s），已中断（进行中的 TOP/PDG cook 已取消）。"
                    f"如需更长时间，请增加 timeout 参数。"
                )
            # 检查停止标志
            if _stop_event and _stop_event.is_set():
                raise ExecOpsMixin._ExecInterrupt("用户已停止执行")
            return _trace_timeout

        # 捕获输出
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        old_trace = sys.gettrace()
        captured_output = io.StringIO()
        captured_error = io.StringIO()

        result = {
            "output": "",
            "return_value": None,
            "error": "",
            "execution_time": 0.0
        }

        try:
            sys.stdout = captured_output
            sys.stderr = captured_error

            # 执行环境：同一个 dict 同时当 globals 和 locals（分开会让代码里定义的函数看不到顶层变量），
            # 并且在多次调用之间保留（像 Jupyter）：模型习惯在上一段里定义 geo / np / 辅助函数、下一段接着用，
            # 每次都新建命名空间时这是 execute_python 失败的头号原因（NameError）。Houdini 重启后清空。
            exec_ns = self._python_namespace()
            keys_before = set(exec_ns)

            # ★ 安装超时 trace
            sys.settrace(_trace_timeout)

            # 源码登记到 linecache：traceback 才能显示出错那一行的代码
            import linecache
            linecache.cache[_EXEC_FILENAME] = (len(code), None, code.splitlines(True), _EXEC_FILENAME)

            # 先 compile 静态判定表达式/语句，避免「先 eval 炸 SyntaxError
            # 再 exec」产生双重 traceback，误导模型以为代码有语法问题
            try:
                tree = compile(code, _EXEC_FILENAME, "eval")
            except SyntaxError:
                tree = None
            except (MemoryError, RecursionError, ValueError):
                tree = None
            if tree is not None:
                return_value = eval(tree, exec_ns)
                result["return_value"] = self._safe_repr(return_value)
            else:
                try:
                    exec(compile(code, _EXEC_FILENAME, "exec"), exec_ns)
                except SyntaxError as e:
                    _src = (e.text or "").rstrip()
                    result["error"] = (
                        f"SyntaxError: {e.msg}（第 {e.lineno} 行）"
                        + (f"\n    {_src}" if _src else "")
                    )
                    result["output"] = captured_output.getvalue()
                    result["execution_time"] = time.time() - start_time
                    return False, result

                # 本次新定义的最后一个变量作为返回值（之前调用留下的不算）
                new_keys = [k for k in exec_ns if k not in keys_before and not k.startswith('_')]
                if new_keys:
                    result["return_value"] = self._safe_repr(exec_ns[new_keys[-1]])

            result["output"] = captured_output.getvalue()

            # 检查 stderr
            stderr_content = captured_error.getvalue()
            if stderr_content:
                result["output"] += f"\n[stderr]\n{stderr_content}"

            result["execution_time"] = time.time() - start_time
            return True, result

        except ExecOpsMixin._ExecInterrupt as e:
            result["error"] = str(e)
            result["output"] = captured_output.getvalue()
            result["execution_time"] = time.time() - start_time
            return False, result

        except Exception as e:
            result["error"] = _format_exec_error(e, code)
            result["output"] = captured_output.getvalue()
            result["execution_time"] = time.time() - start_time
            return False, result

        finally:
            # ★ 必须恢复原始 trace，否则影响后续所有 Python 执行
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    def _python_namespace(self) -> Dict[str, Any]:
        ns = getattr(self, "_py_ns", None)
        if ns is None:
            ns = {'hou': hou, '__builtins__': __builtins__, '__name__': '__houdini_agent__'}
            try:
                import numpy
                ns['np'] = numpy
            except Exception:
                pass
            self._py_ns = ns
        return ns

    def reset_python_namespace(self) -> None:
        self._py_ns = None

    def _safe_repr(self, value: Any, max_length: int = 1000) -> str:
        """安全地获取对象的字符串表示"""
        try:
            # 处理常见类型
            if value is None:
                return "None"
            if isinstance(value, (int, float, bool)):
                return str(value)
            if isinstance(value, str):
                if len(value) > max_length:
                    return repr(value[:max_length] + "...")
                return repr(value)
            if isinstance(value, (list, tuple)):
                if len(value) > 10:
                    items = [self._safe_repr(v, 100) for v in value[:10]]
                    return f"[{', '.join(items)}, ... ({len(value)} items total)]"
                items = [self._safe_repr(v, 100) for v in value]
                return f"[{', '.join(items)}]"
            if isinstance(value, dict):
                if len(value) > 10:
                    items = [f"{k}: {self._safe_repr(v, 100)}" for k, v in list(value.items())[:10]]
                    return f"{{{', '.join(items)}, ... ({len(value)} items total)}}"
                items = [f"{k}: {self._safe_repr(v, 100)}" for k, v in value.items()]
                return f"{{{', '.join(items)}}}"

            # Houdini 对象
            if hou and hasattr(value, 'path'):
                return f"<{type(value).__name__}: {value.path()}>"
            if hou and hasattr(value, 'name'):
                return f"<{type(value).__name__}: {value.name()}>"

            # 默认
            s = repr(value)
            if len(s) > max_length:
                return s[:max_length] + "..."
            return s
        except Exception:
            return f"<{type(value).__name__}>"

    def save_hip(self, file_path: Optional[str] = None) -> Tuple[bool, str]:
        """保存 HIP 文件"""
        if hou is None:
            return False, "未检测到 Houdini API"

        try:
            if file_path:
                hou.hipFile.save(file_path)
                return True, f"已保存到: {file_path}"
            else:
                hou.hipFile.save()
                return True, f"已保存: {hou.hipFile.path()}"
        except Exception as e:
            return False, f"保存失败: {str(e)}"
