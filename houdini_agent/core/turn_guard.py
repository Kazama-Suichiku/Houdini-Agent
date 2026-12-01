# -*- coding: utf-8 -*-
"""回合守卫：模型“干到一半就停”的两类根因与对策（对齐 Claude Code 的做法）。

1. 输出被 token 上限截断（finish_reason = length / max_tokens）：
   不能当作回合结束。按截断位置注入对应的续写提示并继续循环；
   截在工具调用里时，那次调用作废（参数不完整，绝不能执行），让模型拆小重做。
2. 模型主动结束回合，但事情没做完：
   - Stop hook（hooks.json）可以阻止结束，原因作为下一条消息（连续最多 3 次）；
   - 计划（Plan）还有未完成步骤 / Todo 还有未完成项；
   - 回复末尾只是在宣布下一步（“接下来我将……”），却没调用任何工具、也没向用户提问。
   这些情况各注入一次简短提醒，让模型要么立刻继续、要么明确向用户提问后结束。
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional

MAX_TRUNCATION_RECOVERIES = 3
MAX_STOP_HOOK_BLOCKS = 3
MAX_NUDGES = 2

# ───────────── 1. 输出截断 ─────────────

TRUNC_TEXT = ("[系统] 输出达到 token 上限被截断。直接从断点继续——不要道歉、不要复述之前做了什么；"
              "如果断在一句话中间就接着写。剩余工作拆成更小的步骤。")
TRUNC_TOOL = ("[系统] 输出达到 token 上限被截断，截断点落在一次工具调用里：那次调用没有执行，内容也没有保留。"
              "用更短的回复重新发起：把长内容拆成多次小调用（长文件先 write_file 写第一段，再用 edit_file 追加；"
              "长脚本拆成几段 execute_python）。")
TRUNC_THINK = ("[系统] 还在推理时就达到了输出 token 上限，这段推理没有保留。从上面的对话继续："
               "推理大幅简短，直接给出回答或下一个工具调用。")
TRUNC_EMPTY = "[系统] 上一条回复达到输出上限却没有任何可见输出。请立即给出简短的可见回复或工具调用。"
TRUNC_AGAIN = ("[系统] 又一次达到输出 token 上限。如果是在写最终回答：把完整回答压缩到上次长度的一半以内再给一遍"
               "（保留每一项，删细节；代码、数据等必须精确的内容不要缩写）。如果是在干活：把剩下的工作拆得更小继续。")


def is_truncated(finish_reason) -> bool:
    return str(finish_reason or "").lower() in ("length", "max_tokens", "max_output_tokens")


def truncation_message(cut_in_tool: bool, text: str, thinking: str, attempt: int) -> str:
    if attempt > 1:
        return TRUNC_AGAIN
    if cut_in_tool:
        return TRUNC_TOOL
    if not (text or "").strip():
        return TRUNC_THINK if (thinking or "").strip() else TRUNC_EMPTY
    return TRUNC_TEXT


def split_broken_tool_calls(tool_calls: list):
    """返回 (参数完整的调用, 被截断的调用名列表)。"""
    import json
    ok, broken = [], []
    for tc in tool_calls or []:
        args = ((tc or {}).get("function") or {}).get("arguments", "")
        try:
            if isinstance(args, str):
                json.loads(args or "{}")
            ok.append(tc)
        except (ValueError, TypeError):
            broken.append(((tc or {}).get("function") or {}).get("name", "?"))
    return ok, broken


# ───────────── 2. 主动停下 ─────────────

_ANNOUNCE = re.compile(
    r"(接下来|下一步|然后我|我(将|会|要|来|先|再|马上|现在)|让我|现在(开始|来|去|就)|马上(开始|就)|开始(创建|搭建|制作|编写|修复|处理|执行)"
    r"|let me|i'll|i will|i'm going to|next,? i|now i('ll| will)|going to)", re.I)
_QUESTION = re.compile(r"[?？]|(吗|呢|是否|要不要|需不需要|还是|请确认|请告诉我|告诉我)[^。.!！]*$")


def _last_paragraph(text: str) -> str:
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    parts = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
    return parts[-1] if parts else ""


def announces_without_acting(final_text: str) -> bool:
    """回复结尾在宣布要做什么，而不是在汇报结果或向用户提问。"""
    tail = _last_paragraph(final_text)
    if not tail or len(tail) > 600:
        return False
    if _QUESTION.search(tail):
        return False
    last_sentences = re.split(r"(?<=[。.!！])\s*", tail)
    last = " ".join(s for s in last_sentences[-2:] if s)
    return bool(_ANNOUNCE.search(last)) or tail.rstrip().endswith(("：", ":", "…", "..."))


def nudge_message(final_text: str, pending_plan: Iterable[str] = (),
                  pending_todos: Iterable[str] = (), bg_running: Iterable[str] = ()) -> Optional[str]:
    """模型结束回合时是否需要提醒继续；不需要返回 None。"""
    plan = [s for s in pending_plan if s]
    todos = [s for s in pending_todos if s]
    bg = [s for s in bg_running if s]
    if plan:
        items = "；".join(plan[:6])
        return ("[系统] 计划还有未完成的步骤：%s。如果继续需要用户做决定或提供信息，直接向用户提问后结束；"
                "否则现在就调用工具执行下一步，并用 update_plan_step 更新状态。" % items)
    if todos:
        items = "；".join(todos[:6])
        return ("[系统] 任务清单还有未完成项：%s。如果继续需要用户做决定或提供信息，直接向用户提问后结束；"
                "否则现在就调用工具继续，完成一项就用 update_todo 标记。" % items)
    if announces_without_acting(final_text):
        msg = ("[系统] 你的回复结尾说了接下来要做的事，但没有调用任何工具就结束了这一轮。"
               "如果需要用户决定或提供信息才能继续，直接向用户提问后结束；否则现在就调用工具去做，不要只描述计划。")
        if bg:
            msg += "（后台仍在运行：%s——它们完成时会自动通知你，等待它们时不需要继续操作，可以直接说明在等什么后结束。）" % "、".join(bg[:4])
        return msg
    return None
