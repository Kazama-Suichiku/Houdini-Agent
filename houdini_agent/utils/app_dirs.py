# -*- coding: utf-8 -*-
"""用户级数据目录（跨平台）。应用、Houdini 里的 Bridge、UE 插件都从这里取同一个目录，
端口登记 / 日志 / 配置 / 缓存才对得上。不依赖任何第三方库（Houdini / UE 的 Python 里也会导入）。

  Windows  %LOCALAPPDATA%\\HoudiniAgent
  macOS    ~/Library/Application Support/HoudiniAgent
  Linux    $XDG_DATA_HOME/HoudiniAgent（默认 ~/.local/share/HoudiniAgent）
"""

import os
import sys
from pathlib import Path


def data_root() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "HoudiniAgent"


def data_path(*parts) -> Path:
    return data_root().joinpath(*parts)


def display(*parts) -> str:
    """给用户看的路径（报错提示里用）。"""
    return str(data_path(*parts))
