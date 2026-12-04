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

if __name__ == "__main__":
    from houdini_agent.cli.app import main
    sys.exit(main())
