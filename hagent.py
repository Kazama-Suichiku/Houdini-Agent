"""
Houdini Agent - 命令行入口（打包成 hagent.exe；源码里也可以 python hagent.py）
"""

import os
import sys

# 与 launcher.py 相同：优先用仓库 / 安装目录里 lib 下的依赖
_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_LIB_DIR = os.path.join(_ROOT_DIR, "lib")
if os.path.exists(_LIB_DIR):
    if _LIB_DIR in sys.path:
        sys.path.remove(_LIB_DIR)
    sys.path.insert(0, _LIB_DIR)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)


def _apply_pending_update():
    """hagent update 暂存了增量补丁时，在导入 houdini_agent 之前换上（见 houdini_agent/utils/cli_patch.py）。
    出任何问题都只提示一句，照常用旧版本启动。"""
    if getattr(sys, "frozen", False):
        root = os.path.dirname(os.path.abspath(sys.executable))          # Windows：hagent.exe 所在目录
    elif os.path.basename(_ROOT_DIR) == "_internal" and os.path.isdir(os.path.join(os.path.dirname(_ROOT_DIR), "python")):
        root = os.path.dirname(_ROOT_DIR)                                # Linux 独立包
    else:
        return
    stage = os.path.join(root, "_update_staged")
    if not os.path.isdir(stage):
        return
    rel = os.path.join("_internal", "houdini_agent", "utils", "cli_patch.py")
    path = os.path.join(stage, "new", rel)                               # 用新版本自带的应用逻辑
    if not os.path.isfile(path):
        path = os.path.join(root, rel)
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_hagent_cli_patch", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ver, err = mod.apply_staged(root)
    except Exception as e:
        ver, err = None, "%s: %s" % (type(e).__name__, e)
    if ver:
        sys.stderr.write("hagent 已更新到 %s\n" % ver)
    elif err:
        sys.stderr.write("hagent 更新没有应用（%s），这次先用当前版本，下次启动再试。\n" % err)


if __name__ == "__main__":
    _apply_pending_update()
    from houdini_agent.cli.app import main
    sys.exit(main())
