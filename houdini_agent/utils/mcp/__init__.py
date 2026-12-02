# -*- coding: utf-8 -*-
"""Houdini MCP package.

架构：
    hou_core.py  → 底层 Houdini 操作
    client.py    → HoudiniMCP 类，面向内部 AI Agent（直接 Python 调用）
    settings.py  → MCPSettings 配置数据类
    logger.py    → 日志工具

Public APIs:
- HoudiniMCP: UI-side helper client
- MCPSettings / read_settings / get_logger: config and logging
- hou_core: shared Houdini operation primitives
"""
from __future__ import annotations

from .settings import MCPSettings, read_settings
from .logger import get_logger
from .client import HoudiniMCP
from . import hou_core

__all__ = [
    "MCPSettings",
    "read_settings",
    "get_logger",
    "HoudiniMCP",
    "hou_core",
]
