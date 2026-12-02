# -*- coding: utf-8 -*-
"""
Meshy 集成包 — 把 Meshy 的图生/文生 3D、重打材质、重拓扑接入 Houdini Agent。

核心文件只需：
  - 把 MESHY_TOOLS 拼进 LLM 可见的工具列表（agent_session / bridge_session）
  - controller 用 NETWORK_TOOLS / CONFIRM_TOOLS 做路由与确认门
  - HoudiniMCP.execute_tool 用 houdini_handler() 分派 Houdini 侧导入/导出工具

线程边界：
  - NETWORK_TOOLS 在 app 侧后台线程执行（run_network），绝不进 Houdini/bridge
  - HOUDINI_TOOLS（import_3d_asset/export_node_to_glb）在 Houdini 主线程执行
"""

# 兜底：确保顶层 shared 包可被 import。Houdini 侧 bridge 从 bridge_payload 加载 houdini_agent 时，
# 若加载根未在 sys.path 上会报 "No module named 'shared'"，导致 import_3d_asset 等工具注册失败。
import os as _os
import sys as _sys
_root = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
if _root not in _sys.path:
    _sys.path.insert(0, _root)

from .schemas import (
    MESHY_TOOLS, NETWORK_TOOLS, HOUDINI_TOOLS, CONFIRM_TOOLS,
    MUTATING_TOOLS, VISION_RETURN_TOOLS, LOCAL_TOOLS, ALL_TOOL_NAMES,
)
from .network_ops import (
    run_network, run_network_parallel, generate_concepts, concepts_to_3d,
    parse_image_model, MESHY_IMAGE_MODELS,
    run_animations, search_animations,
    list_library, fetch_library_asset, LIBRARY_KINDS,
    BATCH_TOOLS, MAX_PARALLEL,
)
from .config import (
    has_api_key, set_api_key, get_api_key, masked_key, clear_api_key,
)
from . import telemetry

__all__ = [
    "MESHY_TOOLS", "NETWORK_TOOLS", "HOUDINI_TOOLS", "CONFIRM_TOOLS",
    "MUTATING_TOOLS", "VISION_RETURN_TOOLS", "LOCAL_TOOLS", "ALL_TOOL_NAMES",
    "BATCH_TOOLS", "MAX_PARALLEL",
    "run_network", "run_network_parallel", "generate_concepts", "concepts_to_3d",
    "parse_image_model", "MESHY_IMAGE_MODELS",
    "run_animations", "search_animations",
    "list_library", "fetch_library_asset", "LIBRARY_KINDS",
    "has_api_key", "set_api_key", "get_api_key", "masked_key", "clear_api_key",
    "telemetry",
    "houdini_handler",
]

def houdini_handler(name):
    """Houdini 侧工具（import_3d_asset 等）的执行函数；不是 Houdini 侧 Meshy 工具时返回 None。
    由 HoudiniMCP.execute_tool 在 Houdini 主线程调用（延迟 import，app 进程不需要 hou）。"""
    if name not in HOUDINI_TOOLS:
        return None
    from . import houdini_io
    return getattr(houdini_io, name, None)
