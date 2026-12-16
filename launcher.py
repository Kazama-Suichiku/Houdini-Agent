"""
Houdini Agent - Launcher
"""

import sys
import os

# ============================================================
# 强制使用本地 lib 目录中的依赖库
# ============================================================
_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_LIB_DIR = os.path.join(_ROOT_DIR, 'lib')

if os.path.exists(_LIB_DIR):
    if _LIB_DIR in sys.path:
        sys.path.remove(_LIB_DIR)
    sys.path.insert(0, _LIB_DIR)

# ============================================================

def launch_external_agent():
    """启动独立程序：通过 Bridge 连接正在运行的 Houdini。"""
    repo_root = os.path.dirname(os.path.abspath(__file__))
    tool_path = os.path.join(repo_root, "houdini_agent")
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    if tool_path not in sys.path:
        sys.path.insert(0, tool_path)
    frozen = getattr(sys, "frozen", False)
    try:
        if frozen:
            from houdini_agent.utils import updater
            if updater.hand_over_to_updater():
                return 0            # 后台正在替换文件：先退出，换完由脚本打开
        from houdini_agent.ui import external_app
        code = external_app.main()
        if frozen and code == 0:
            updater.clear_startup_attempts()
        return code
    except Exception:
        _report_startup_failure()
        return 1


def _report_startup_failure():
    """无控制台的打包 exe 里 print 不可见：把异常写进 launcher.log 并弹出系统错误框。"""
    import traceback
    tb = traceback.format_exc()
    try:
        from houdini_agent.utils.app_dirs import display
        log = display("launcher.log")
    except Exception:
        log = os.path.join(os.path.expanduser("~"), "HoudiniAgent", "launcher.log")
    try:
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write("Startup failed:\n" + tb)
    except OSError:
        pass
    if sys.stderr is not None:
        sys.stderr.write(tb)
    if sys.platform == "win32":
        import ctypes
        last = tb.strip().splitlines()[-1]
        ctypes.windll.user32.MessageBoxW(
            None, f"Houdini Agent 启动失败：\n{last}\n\n详细信息已写入：\n{log}", "Houdini Agent", 0x10)


if __name__ == "__main__":
    sys.exit(launch_external_agent())
