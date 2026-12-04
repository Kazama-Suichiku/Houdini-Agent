# -*- coding: utf-8 -*-
"""终端里的排版：Markdown 正文（按行）、表格、代码高亮、diff、进度条。

正文是流式到达的，所以按「整行」排版：一行写完才输出，行内的 **粗体** / `代码` / 链接 / 节点路径
才能完整识别；表格要等整张表到齐才能算列宽。只依赖标准库（不引入 pygments），
代码高亮是覆盖 Python / VEX / Shell / JSON 的小型词法着色，足够终端里阅读。
"""

import re

from .term import c, cwidth, dwidth, width

# ------------------------------------------------------------------ 行内

_NODE_PATH = r"/(?:obj|out|mat|stage|ch|shop|tasks|img)(?:/[\w.\-]+)+"
_INLINE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|(?P<bold>\*\*[^*\n]+\*\*)"
    r"|(?P<link>\[[^\]\n]+\]\([^)\s]+\))"
    r"|(?P<node>(?<![\w/:.])" + _NODE_PATH + r")"
)


def inline(text, base=()):
    """行内 Markdown → 带颜色的终端文字。base：整行的底样式（如引用的斜体）。"""
    out, pos = [], 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append(c(text[pos:m.start()], *base))
        tok = m.group(0)
        if m.group("code"):
            out.append(c(tok[1:-1], "sky"))
        elif m.group("bold"):
            out.append(c(tok[2:-2], "bold", "text", *base))
        elif m.group("link"):
            label, url = tok[1:].split("](", 1)
            out.append(c(label, "underline", "blue") + c(" " + url[:-1], "faint")
                       if not url.startswith("node:") else c(label, "teal", "underline"))
        else:
            out.append(c(tok, "teal"))
        pos = m.end()
    if pos < len(text):
        out.append(c(text[pos:], *base))
    return "".join(out)


# ------------------------------------------------------------------ 块级（一行一行）

_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUM = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_TASK = re.compile(r"^\[([ xX])\]\s+(.*)$")
_HR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


def line(ln):
    """一行正文（不含表格行）→ 排好版的终端行。"""
    m = _HEAD.match(ln)
    if m:
        level, text = len(m.group(1)), m.group(2)
        if level == 1:
            return c("▍", "violet") + c(text, "bold", "violet")
        if level == 2:
            return c(text, "bold", "blue")
        return c(text, "bold", "text")
    if _HR.match(ln):
        return c("─" * min(width() - 4, 60), "rule")
    m = _BULLET.match(ln)
    if m:
        ind, body = m.group(1), m.group(2)
        t = _TASK.match(body)
        if t:
            done = t.group(1) != " "
            return ind + (c("✓ ", "teal") + c(t.group(2), "gray", "strike") if done else c("○ ", "gray") + inline(t.group(2)))
        bullet = "•" if len(ind) < 2 else "◦"
        return ind + c(bullet + " ", "blue") + inline(body)
    m = _NUM.match(ln)
    if m:
        return m.group(1) + c(m.group(2) + ".", "blue") + " " + inline(m.group(3))
    if ln.startswith(">"):
        return c("│ ", "faint") + inline(ln.lstrip("> "), ("italic", "gray"))
    return inline(ln)


def is_table_line(ln):
    s = ln.strip()
    return s.startswith("|") and s.count("|") >= 2


def table(lines):
    """Markdown 表格 → 带框线的对齐表格（列宽按显示宽度，太宽时按比例收窄并截断）。"""
    rows = []
    for ln in lines:
        s = ln.strip().strip("|")
        cells = [x.strip() for x in s.split("|")]
        if all(re.fullmatch(r":?-{2,}:?", x or "") for x in cells):
            continue
        rows.append(cells)
    if not rows:
        return []
    n = max(len(r) for r in rows)
    rows = [r + [""] * (n - len(r)) for r in rows]
    plain = [[_plain(x) for x in r] for r in rows]
    widths = [max(dwidth(r[i]) for r in plain) for i in range(n)]
    room = width() - 4 - (3 * n + 1)
    while sum(widths) > room and max(widths) > 6:
        k = widths.index(max(widths))
        widths[k] -= 1
    bar = lambda l, m, r: c(l + m.join("─" * (w + 2) for w in widths) + r, "faint")
    out = [bar("┌", "┬", "┐")]
    for k, r in enumerate(plain):
        cells = []
        for i, x in enumerate(r):
            x = fit(x, widths[i])
            txt = c(x, "bold", "text") if k == 0 else inline(x)
            cells.append(" " + txt + " " * (widths[i] - dwidth(x)) + " ")
        out.append(c("│", "faint") + c("│", "faint").join(cells) + c("│", "faint"))
        if k == 0 and len(plain) > 1:
            out.append(bar("├", "┼", "┤"))
    out.append(bar("└", "┴", "┘"))
    return out


def _plain(x):
    """单元格的显示文字（去掉行内 Markdown 记号，列宽才算得准）。"""
    x = re.sub(r"\*\*([^*]+)\*\*", r"\1", x)
    x = re.sub(r"`([^`]+)`", r"\1", x)
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", x)


def fit(text, n):
    if dwidth(text) <= n:
        return text
    out, w = "", 0
    for ch in text:
        cw = cwidth(ch)
        if w + cw > n - 1:
            break
        out += ch
        w += cw
    return out + "…"


# ------------------------------------------------------------------ 代码高亮

_KW = {
    "python": "and as assert async await break class continue def del elif else except finally for from global "
              "if import in is lambda nonlocal not or pass raise return try while with yield None True False self",
    "vex": "if else for foreach while do break continue return int float vector vector2 vector4 matrix matrix3 "
           "string dict void export function struct const",
    "shell": "if then else elif fi for in do done while case esac function return export set echo cd exit",
    "json": "true false null",
}
_LANG = {"py": "python", "python": "python", "python3": "python", "vex": "vex", "vfl": "vex", "c": "vex",
         "cpp": "vex", "glsl": "vex", "sh": "shell", "bash": "shell", "shell": "shell", "powershell": "shell",
         "ps1": "shell", "pwsh": "shell", "cmd": "shell", "bat": "shell", "json": "json", "hscript": "shell"}
_TOK = re.compile(
    r"(?P<com>#[^\n]*|//[^\n]*)"
    r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
    r"|(?P<attr>[@$][A-Za-z_]\w*)"
    r"|(?P<num>\b\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\b)"
    r"|(?P<word>[A-Za-z_]\w*)(?P<call>\s*\()?"
)


def highlight(code_line, lang):
    kind = _LANG.get((lang or "").lower(), "python" if not lang else "")
    if not kind:
        return c(code_line, "text")
    kws = set(_KW[kind].split())
    out, pos = [], 0
    for m in _TOK.finditer(code_line):
        if m.start() > pos:
            out.append(c(code_line[pos:m.start()], "text"))
        tok = m.group(0)
        if m.group("com"):
            if kind == "python" and tok.startswith("//"):
                out.append(c(tok, "text"))
            elif kind == "vex" and tok.startswith("#") and not re.match(r"#\s*(include|define|pragma|if|endif)", tok):
                out.append(c(tok, "text"))
            else:
                out.append(c(tok, "faint", "italic"))
        elif m.group("str"):
            out.append(c(tok, "teal"))
        elif m.group("attr"):
            out.append(c(tok, "amber"))
        elif m.group("num"):
            out.append(c(tok, "#FF9E64"))
        else:
            word = m.group("word")
            if word in kws:
                out.append(c(word, "violet"))
            elif m.group("call"):
                out.append(c(word, "blue"))
            else:
                out.append(c(word, "text"))
            if m.group("call"):
                out.append(c(m.group("call"), "text"))
        pos = m.end()
    if pos < len(code_line):
        out.append(c(code_line[pos:], "text"))
    return "".join(out)


def code_block(code, lang="", max_lines=None, indent="  "):
    """带标题和行号的代码框。"""
    lines = str(code or "").rstrip("\n").split("\n")
    more = 0
    if max_lines and len(lines) > max_lines:
        more = len(lines) - max_lines
        lines = lines[:max_lines]
    W = max(20, min(width() - len(indent) - 2, 110))
    label = (lang or "code").lower()
    out = [indent + c("╭─ ", "faint") + c(label, "gray") + c(" " + "─" * max(2, W - 4 - dwidth(label)), "faint")]
    nw = len(str(len(lines) + more))
    for i, ln in enumerate(lines, 1):
        out.append(indent + c("│ ", "faint") + c(str(i).rjust(nw), "faint") + "  " + highlight(ln.expandtabs(4), lang))
    if more:
        out.append(indent + c("│ ", "faint") + c("… 还有 %d 行" % more, "gray"))
    out.append(indent + c("╰" + "─" * (W - 1), "faint"))
    return out


# ------------------------------------------------------------------ diff

def diff_block(path, text, max_lines=None, indent="    ", lang=""):
    """textdiff.unified 产出的 diff → 有底色、行号的终端块。返回 (行列表, 新增数, 删除数)。"""
    lines = str(text or "").split("\n")
    add = sum(1 for ln in lines if ln.startswith("+"))
    rem = sum(1 for ln in lines if ln.startswith("-"))
    W = max(30, min(width() - len(indent) - 1, 120))
    head = indent + c("╭ ", "faint") + c(path, "text") + "  " + c("+%d" % add, "teal") + " " + c("−%d" % rem, "rose")
    out = [head]
    shown = 0
    old_no = new_no = 0
    lang = lang or _lang_of(path)
    for idx, ln in enumerate(lines):
        if max_lines and shown >= max_lines:
            rest = sum(1 for x in lines[idx:] if x[:1] in "+-")
            out.append(indent + c("│ ", "faint") + c("… 还有 %d 行改动，/diff 查看完整内容" % rest, "gray"))
            break
        if ln.startswith("@@"):
            m = re.match(r"@@ (\d+),(\d+)", ln)
            if m:
                old_no, new_no = int(m.group(1)), int(m.group(2))
                if shown:
                    out.append(indent + c("┆", "faint"))
            else:
                out.append(indent + c("│ ", "faint") + c(ln[3:], "gray"))
            continue
        tag, body = ln[:1], ln[1:].expandtabs(4)
        if tag == "+":
            no, mark, bg, fg = new_no, "+", "bg:bg.add", "teal"
            new_no += 1
        elif tag == "-":
            no, mark, bg, fg = old_no, "−", "bg:bg.del", "rose"
            old_no += 1
        else:
            no, mark, bg, fg = new_no, " ", None, None
            old_no += 1
            new_no += 1
        num = str(no).rjust(4)
        if bg:
            body_fit = fit(body, W - 8)
            pad = " " * max(0, W - 8 - dwidth(body_fit))
            out.append(indent + c("│", "faint") + c(num + " " + mark + " ", fg, bg) + c(body_fit + pad, "text", bg))
        else:
            out.append(indent + c("│", "faint") + c(num + "   ", "faint") + highlight(fit(body, W - 8), lang))
        shown += 1
    out.append(indent + c("╰", "faint"))
    return out, add, rem


def _lang_of(path):
    p = str(path or "").lower()
    for ext, lang in ((".py", "python"), (".vfl", "vex"), (".vex", "vex"), (".h", "vex"), (".json", "json"),
                      (".sh", "shell"), (".ps1", "shell"), (".bat", "shell"), (".cmd", "shell")):
        if p.endswith(ext):
            return lang
    if "snippet" in p or "wrangle" in p:
        return "vex"
    if "python" in p:
        return "python"
    return "text"


# ------------------------------------------------------------------ 小部件

def bar(frac, n=10, on="violet", off="rule"):
    """▰▰▰▱▱ 进度条。"""
    frac = max(0.0, min(1.0, float(frac or 0)))
    k = int(round(frac * n))
    return c("▰" * k, on) + c("▱" * (n - k), off)


_EMOJI = re.compile("[\u26a0\u26d4\u2705\u274c\u2757\u2753\u2b50\u26a1\u2728\u2733\u2734\u2747\u2714\u2716"
                    "\U0001F300-\U0001FAFF\ufe0f]")


def no_emoji(text):
    """去掉会在终端里显示成彩色 emoji 的符号（⛔ ⚠ ✅ …），它们和终端配色格格不入。"""
    return _EMOJI.sub("", str(text or "")).replace("  ", " ").strip()
