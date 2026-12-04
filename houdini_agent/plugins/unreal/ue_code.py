# -*- coding: utf-8 -*-
"""UE 侧：C++ 相关（类在哪个模块、include 什么；Live Coding）。依赖辅助插件 1.7 的 HoudiniAgentCodeLibrary。"""

from __future__ import annotations

import json

import unreal


def _lib():
    return getattr(unreal, "HoudiniAgentCodeLibrary", None)


def _err(msg):
    return {"success": False, "error": msg}


_NO_HELPER = "需要 Houdini Agent 辅助插件 1.7 以上（ue_status 看是否已加载；由 Agent 用 ue_setup(action='launch') 打开工程会自动带上）"


def code_class_info(args, stop):
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    text = lib.describe_class(str(args.get("name") or ""))
    if not text:
        return _err(unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    return {"success": True, "result": json.loads(text)}


def code_live_status(args, stop):
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    return {"success": True, "result": json.loads(lib.live_coding_status())}


def code_live_compile(args, stop):
    """阻塞到 Live Coding 编完（编辑器这段时间不响应）。"""
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    res = lib.live_coding_compile()
    if not res:
        return _err(unreal.HoudiniAgentLandscapeLibrary.get_last_error())
    return {"success": True, "result": res}


TOOLS = {"code_class_info": code_class_info, "code_live_status": code_live_status, "code_live_compile": code_live_compile}
