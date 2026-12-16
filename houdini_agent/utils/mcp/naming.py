# -*- coding: utf-8 -*-
"""把任意名字（中文、空格、标点）换成目标软件收的名字；丢了信息就补原名的短哈希：
不同的原名不会撞成同一个，同一个原名每次得到同样的结果。"""
from __future__ import annotations

import hashlib
import re


def _tag(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]


def node_name(text: str, fallback: str = "asset") -> str:
    """Houdini 节点名：只能用 ASCII 字母、数字、下划线，且不能全是数字。"""
    text = str(text or "").strip()
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")
    if not text:
        return fallback
    if text.isascii() and re.search(r"[A-Za-z_]", name):
        return name
    return "%s_%s" % (name or fallback, _tag(text))


def asset_name(text: str, keep: str = "", fallback: str = "asset") -> str:
    """引擎资产 / 文件名：文字（含中文）、数字、下划线和 keep 里的字符原样保留。"""
    text = str(text or "").strip()
    name = re.sub(r"[^\w%s]+" % re.escape(keep), "_", text)[:80]
    if not text:
        return fallback
    if name == text:
        return name
    return "%s_%s" % (name.strip("_") or fallback, _tag(text))
