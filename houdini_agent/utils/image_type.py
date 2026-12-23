# -*- coding: utf-8 -*-
"""按文件头判断图片的真实格式。

扩展名和服务器给的类型都不可靠（YouTube 的 .jpg 预览图实际是 WebP）。Anthropic 会核对声明的格式和内容，
不一致就 400；图片留在历史里，这个对话之后每次请求都会失败。所以发请求前统一校正。
"""

import base64
from typing import Any, Dict, List

# 各家模型都接受的格式
MODEL_IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")


def sniff(raw: bytes) -> str:
    """文件头 → MIME；不是已知的位图格式返回空串。"""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith(b"BM"):
        return "image/bmp"
    return ""


def _real_type(b64: str, declared: str) -> str:
    """base64 图片的真实类型；认不出来就沿用声明的。"""
    try:
        return sniff(base64.b64decode(b64[:32])) or declared
    except ValueError:
        return declared


def _fix_part(part: Any) -> Any:
    if not isinstance(part, dict):
        return part
    if part.get("type") == "image" and isinstance(part.get("source"), dict):
        src = part["source"]
        if src.get("type") == "base64":
            mt = _real_type(src.get("data") or "", src.get("media_type") or "")
            if mt != src.get("media_type"):
                return {**part, "source": {**src, "media_type": mt}}
    elif part.get("type") == "image_url" and isinstance(part.get("image_url"), dict):
        head, sep, data = str(part["image_url"].get("url") or "").partition(";base64,")
        if sep and head.startswith("data:"):
            mt = _real_type(data, head[5:])
            if mt != head[5:]:
                return {**part, "image_url": {**part["image_url"], "url": "data:%s;base64,%s" % (mt, data)}}
    return part


def fix_message_images(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """返回图片类型都与内容一致的消息列表；没有标错的消息原样带上，不改动传入的历史。"""
    out = []
    for m in messages:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list):
            fixed = [_fix_part(p) for p in c]
            if any(a is not b for a, b in zip(fixed, c)):
                m = {**m, "content": fixed}
        out.append(m)
    return out
