# -*- coding: utf-8 -*-
"""对话标题：第一条消息发出时，让模型另起一个小请求概括成短标题（不带工具、不思考）。

侧栏先用消息开头几个字占位；标题回来后替换（用户这期间手动改过名就不动）。"""

import re
from typing import Any

PROMPT = (
    "给下面这条对话的开场消息起一个简短标题，概括用户要做的事。\n"
    "- 用消息的语言；中文 4–12 个字，英文 2–6 个词。\n"
    "- 不加引号、句号、表情和「标题：」之类的前缀，只输出标题本身。\n\n"
    "消息：\n%s"
)
MAX_INPUT = 2000
MAX_TOKENS = 40
MAX_LEN = 30

_THINK = re.compile(r"<think>[\s\S]*?</think>", re.I)
_LABEL = re.compile(r"^(标题|title)\s*[:：]\s*", re.I)


def placeholder(text: str) -> str:
    """标题回来之前的占位：消息开头，去掉换行。"""
    return re.sub(r"\s+", " ", text or "").strip()[:14]


def clean(text: str) -> str:
    t = _THINK.sub("", text or "").strip()
    t = t.splitlines()[0].strip() if t else ""
    t = _LABEL.sub("", t).strip()
    t = t.strip('"“”「」『』\'`*#').strip().rstrip("。.!！")
    return t[:MAX_LEN].strip()


def generate(client: Any, text: str, model: str, provider: str) -> str:
    """同步生成标题；失败返回空串。client 应是独立的 AIClient（不要和正在跑的这一轮共用停止事件）。"""
    msgs = [{"role": "user", "content": PROMPT % (text or "")[:MAX_INPUT]}]
    chunks = []
    for ch in client.chat_stream(messages=msgs, model=model, provider=provider, temperature=0.2,
                                 max_tokens=MAX_TOKENS, tools=None, enable_thinking=False):
        if not isinstance(ch, dict):
            continue
        kind = ch.get("type")
        if kind == "content":
            chunks.append(ch.get("content", ""))
        elif kind == "error":
            return ""
    return clean("".join(chunks))
