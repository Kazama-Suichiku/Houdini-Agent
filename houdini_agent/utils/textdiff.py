# -*- coding: utf-8 -*-
"""文本改动的 diff：给界面显示用（工具结果里的 _diff 字段，不发给模型）。

格式是精简的统一 diff，每个改动块以「@@ 旧起始行,新起始行」开头，后面是 " "/"-"/"+" 开头的行：
    @@ 12,12
     上下文
    -旧行
    +新行
"""

from __future__ import annotations

import difflib

MAX_LINES = 400        # diff 最多带这么多行，再多界面也看不过来


def unified(old: str, new: str, context: int = 3, max_lines: int = MAX_LINES) -> str:
    a = str(old or "").replace("\r\n", "\n").split("\n")
    b = str(new or "").replace("\r\n", "\n").split("\n")
    if old in ("", None):
        a = []
    # 两边都以换行结尾时最后那个空行不算一行（不然 diff 末尾总多一行空的上下文）
    if b and b[-1] == "" and (not a or a[-1] == ""):
        b = b[:-1]
        a = a[:-1] if a else a
    out = []
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(context):
        i1, j1 = group[0][1], group[0][3]
        out.append("@@ %d,%d" % (i1 + 1, j1 + 1))
        for tag, x1, x2, y1, y2 in group:
            if tag == "equal":
                out += [" " + ln for ln in a[x1:x2]]
                continue
            if tag in ("replace", "delete"):
                out += ["-" + ln for ln in a[x1:x2]]
            if tag in ("replace", "insert"):
                out += ["+" + ln for ln in b[y1:y2]]
    if len(out) > max_lines:
        rest = sum(1 for ln in out[max_lines:] if ln[:1] in "+-")
        out = out[:max_lines] + ["@@ … 还有 %d 行改动没有显示" % rest]
    return "\n".join(out)


def stats(diff: str):
    """(新增行数, 删除行数)"""
    add = rem = 0
    for ln in str(diff or "").split("\n"):
        if ln.startswith("+"):
            add += 1
        elif ln.startswith("-"):
            rem += 1
    return add, rem
