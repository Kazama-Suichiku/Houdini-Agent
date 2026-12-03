# -*- coding: utf-8 -*-
"""预测用户下一句（对照 Claude Code 的 prompt suggestion）。

回合结束后，把整段对话原样（同一模型、同一工具列表，前缀命中提示缓存）加一条指令发出去，让模型只回
用户接下来最可能打的那句话；不准调用工具。结果经过一组规则过滤（太长、评价性、AI 口吻、元话语…），
过了就显示在输入框的占位符里：Tab 填进输入框，空输入框按 Enter 直接发送。
"""

from __future__ import annotations

import re
from typing import Optional

PROMPT = """[SUGGESTION MODE: 预测用户接下来会在输入框里打什么。]

先看用户最近几条消息和最初的要求。

你的任务是预测【用户】会打的话——不是你觉得他该做什么。

检验标准：用户看到会不会想"我正要打这句"？

例子：
用户说"修好再跑一下测试"，已修好 → "跑一下测试"
做完一个改动 → "截图看看效果"
你给了几个选项 → 按对话推断用户会选的那个
你在问要不要继续 → "继续" 或 "可以"
任务完成、有明显的下一步 → "推送" / "保存一下 hip"
出错或误解之后 → 不给（让用户自己判断）

要具体："跑一下测试" 好过 "继续"。

绝不给：
- 评价（"不错""谢谢"）
- 问句（"那……呢？"）
- AI 口吻（"让我……""我来……""这是……"）
- 用户没提过的新想法
- 多句话

下一步从用户说过的话里看不出来，就什么都不回。
可能不安全或敏感（安全事件、凭据、隐私等）的也不回。

格式：2–12 个词（中文 2–20 个字），跟用户的说话风格和语言一致。或者什么都不回。

只回这句话本身，不要引号、不要解释。"""

MAX_TOKENS = 60
MIN_ASSISTANT_TURNS = 2        # 对话太短不预测
UNUSED_BACKOFF = 3             # 连续 N 次没采纳后，改成每 N+1 轮才预测一次

_LABEL = re.compile(r"^\s*(suggested\s+(response|reply|input|prompt)|suggestion|response|reply|answer|output|result|"
                    r"建议|回复|答案|输出|结果|预测)\s*[:：]\s*", re.I)
_WRAP = re.compile(r"^<(suggestion|response|output|answer|result)>([\s\S]*)</\1>$", re.I)
_HAN = re.compile(r"[一-鿿]")
_EVAL = re.compile(r"thanks|thank you|looks good|sounds good|that works|nice|great|perfect|makes sense|awesome|"
                   r"谢谢|感谢|多谢|不错|很好|太好了|完美|好的谢谢|辛苦了", re.I)
_VOICE = re.compile(r"^(let me|i'll|i've|i'm|i can|i would|i think|here's|here is|that's|this is|you can|you should|"
                    r"sure,|of course|certainly|让我(?!们)|我来|我会|我将|我已经|这是|你可以|好的，我)", re.I)
_META = re.compile(r"^(nothing( to suggest)?|no suggestion|silence|stay silent|\(.*\)|\[.*\]|（.*）|【.*】|"
                   r"无|没有建议|不回|不给|沉默|保持沉默|无建议)$", re.I)
_SHORT_OK = {"yes", "ok", "okay", "push", "commit", "continue", "stop", "no", "继续", "可以", "推送", "好", "改", "提交", "停"}


def clean(text: str) -> str:
    t = re.sub(r"<think>[\s\S]*?</think>", "", text or "").strip()
    m = _WRAP.match(t)
    if m:
        t = m.group(2)
    t = _LABEL.sub("", t).strip().strip('"“”「」\'').strip()
    return t


def _words(t: str) -> float:
    """词数：中文按 2 个字一个词估。"""
    han = len(_HAN.findall(t))
    other = len([w for w in re.sub(r"[一-鿿]", " ", t).split() if w])
    return other + han / 2.0


def reject_reason(t: str) -> Optional[str]:
    """不该显示的返回原因，能用的返回 None。"""
    if not t:
        return "empty"
    low = t.lower()
    if low in ("done", "完成", "完成了") or _META.match(t.strip()):
        return "meta_text"
    if low.startswith(("api error", "prompt is too long", "request timed out", "invalid api key")):
        return "error_message"
    if re.match(r"^\w+:\s", t):
        return "prefixed_label"
    n = _words(t)
    if n < 1 or (n < 2 and low not in _SHORT_OK and not t.startswith("/")):
        return "too_few_words"
    if n > 12 or len(t) >= 100:
        return "too_long"
    if re.search(r"[.!?]\s+[A-Z]|[。！？]\s*\S", t):
        return "multiple_sentences"
    if re.search(r"[\n*`#]", t):
        return "has_formatting"
    if t.endswith(("?", "？")):
        return "question"
    if _EVAL.search(t):
        return "evaluative"
    if _VOICE.match(t):
        return "claude_voice"
    return None


def skip_reason(history: list, state: dict) -> Optional[str]:
    """这一轮要不要预测。state 是 controller 维护的 {"unused": 连续没采纳次数, "eligible": 计数}。"""
    n_ai = sum(1 for m in history or [] if m.get("role") == "assistant")
    if n_ai < MIN_ASSISTANT_TURNS:
        return "early_conversation"
    if state.get("unused", 0) >= UNUSED_BACKOFF:
        state["eligible"] = state.get("eligible", 0) + 1
        if state["eligible"] % (UNUSED_BACKOFF + 1):
            return "unused_streak"
    return None
