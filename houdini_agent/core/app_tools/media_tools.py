# -*- coding: utf-8 -*-
"""show_video：把视频或图片序列放进对话里给用户看（界面自带播放器，能逐帧查看）。

工具刚导出的视频 / 渲染帧在结果里出现路径时会自动显示；这个工具用于自动识别不到的情况
（文件是之前生成的、别的程序写的、结果里没写路径），或想指定图片序列的帧率。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

TOOLS = [{
    "type": "function",
    "function": {
        "name": "show_video",
        "description": (
            "Show a video file or a rendered image sequence to the user as a player in the chat (frame stepping "
            "included). Videos and frame sequences a tool just wrote are shown automatically when their path appears "
            "in the tool result; call this when that did not happen (older file, written by another program, result "
            "without the path) or to set a sequence's frame rate. You do not see the video yourself: to check frames "
            "use read_image on individual frames."),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": (
                    "Video file (mp4 / mov / webm / mkv / avi / gif), one frame of a sequence (shot.0001.png), a "
                    "sequence pattern (shot.$F4.png, shot.####.exr, shot.%04d.jpg) or a folder holding the output")},
                "fps": {"type": "number", "description": "Frame rate for an image sequence (default 24)"},
            },
            "required": ["path"],
        },
    },
}]

READONLY = {"show_video"}
CONFIRM: set = set()
DEFERRED: set = set()


def handle(ctx, name: str, kw: dict) -> Optional[Dict[str, Any]]:
    if name != "show_video":
        return None
    fn = getattr(ctx, "app_show_video", None)
    if fn is None:
        return {"success": False, "error": "只有桌面 App 的对话界面能播放视频；文件在：%s" % kw.get("path", "")}
    return fn(kw.get("path", ""), kw.get("fps") or 0)
