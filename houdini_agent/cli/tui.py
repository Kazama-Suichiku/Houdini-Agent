# -*- coding: utf-8 -*-
"""交互模式的终端界面：启动时的欢迎页 + 常驻在底部的输入框。

输入框用 prompt_toolkit，跑在后台线程自己的 asyncio 循环里（主线程是 Qt 事件循环）。
patch_stdout 让主线程写出的回复显示在输入框上方，输入框始终留在最底下：

    ·•●•· 运行 create_node  12s · Esc 停止          ← 运行中才有（一颗光点沿着连线来回跑）
    ▸ 输入…                                         ← 占位提示 / 正在回答的问题
     AGENT  ● H21.0 · forest.hip   上下文 ▰▰▱▱▱ 38%      claude-opus-5-5 · high   ← 状态栏（整行底色）

按键：Enter 发送，Ctrl+J 换行（粘贴多行原样保留），Tab 补全命令，Shift+Tab 切换模式，
Esc 停止回复，Ctrl+C 清空输入 / 停止 / 连按两次退出，空输入时 Ctrl+D 退出。
"""

import asyncio
import math
import os
import threading
import time

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import Condition, to_filter
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.controls import BufferControl
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style

from . import term
from .term import c, cwidth, dwidth, gradient

P = term.PALETTE

# 品牌标志：五片月牙叶片组成的涡旋。几何与 tools/make_app_icon.py 相同（那边改了这里一起改），
# 用四分块字符（每格 2×2 像素）采样，每片叶片一种颜色，从青到紫绕一圈。
_N, _RC, _RA, _RB, _OFF, _ANG = 5, 21.0, 17.0, 14.5, 10.5, 125.0
MARK_COLORS = ["#2DD4BF", "#38BDF8", "#7AA2F7", "#9D8CF8", "#BB9AF7"]
_QUAD = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"


def _blades():
    out = []
    for i in range(_N):
        t = math.radians(-90 + i * 360 / _N)
        ax, ay = _RC * math.cos(t), _RC * math.sin(t)
        u = t + math.radians(_ANG)
        out.append(((ax, ay), (ax + _OFF * math.cos(u), ay + _OFF * math.sin(u))))
    return out


def mark(rows=8):
    """标志 → 每行 [(字符, 叶片号 或 -1)]。终端字符格约 1:2，所以列数取行数的两倍。"""
    blades = _blades()

    def blade_at(x, y):
        for i, (a, b) in enumerate(blades):
            if (x - a[0]) ** 2 + (y - a[1]) ** 2 <= _RA * _RA and (x - b[0]) ** 2 + (y - b[1]) ** 2 > _RB * _RB:
                return i
        return -1

    cols, span, S = rows * 2, 84.0, 4
    W, H = cols * 2, rows * 2
    out = []
    for r in range(rows):
        line = []
        for cc in range(cols):
            bits, votes = 0, {}
            for k, (dx, dy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
                px, py = cc * 2 + dx, r * 2 + dy
                hit = {}
                for sy in range(S):
                    for sx in range(S):
                        bi = blade_at(((px + (sx + .5) / S) / W - .5) * span, ((py + (sy + .5) / S) / H - .5) * span)
                        if bi >= 0:
                            hit[bi] = hit.get(bi, 0) + 1
                if sum(hit.values()) >= S * S / 2:
                    bits |= (1, 2, 4, 8)[k]
                    for bi, v in hit.items():
                        votes[bi] = votes.get(bi, 0) + v
            line.append((_QUAD[bits], max(votes, key=votes.get) if votes else -1))
        out.append(line)
    return out


def mark_lines(rows=8):
    return ["".join(c(ch, MARK_COLORS[bi]) if bi >= 0 else ch for ch, bi in line) for line in mark(rows)]


PLACEHOLDERS = [
    "试试「检查 /obj 下所有报错并修好」",
    "试试「做一块带裂缝和苔藓的程序化石墙」",
    "试试「把选中的模型减面到 5 万面并展 UV」",
    "试试「解释一下这个 VEX wrangle 在做什么」",
]

MODES = ("Agent", "Plan", "Ask")
NL = chr(10)


# ------------------------------------------------------------------ 宽度工具（中文占两格）

def fit(text, n):
    """纯文本截到 n 格宽，超出用 … 结尾。"""
    text = " ".join(str(text or "").split())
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


def pad(s, n, align="left"):
    gap = max(0, n - dwidth(s))
    if align == "center":
        return " " * (gap // 2) + s + " " * (gap - gap // 2)
    return s + " " * gap


# ------------------------------------------------------------------ 欢迎面板

def _whats_new(version, limit=3):
    try:
        from houdini_agent.utils import release_notes
        rels = release_notes.load("zh")
        r = next((x for x in rels if x["version"] == version), rels[0] if rels else None)
        if r:
            return [x for k in ("added", "improved", "fixed") for x in r[k]][:limit]
    except Exception:
        pass
    return []


def welcome(info):
    """info: version, greeting, model, provider, mode, sid, cwd, session。返回要输出的行。
    左边是标志，右边是名字和当前配置；下面一条细线分隔新功能和上手提示。没有外框。"""
    W = min(term.width(), 110)
    logo = mark_lines(8) if W >= 64 else []
    LW = 16 + 4 if logo else 2
    R = W - LW - 2
    kv = lambda k, v: c(pad(k, 6), "faint") + c(fit(v, R - 7), "text")
    right = [
        "",
        gradient("Houdini Agent", "#2DD4BF", "#BB9AF7", "bold") + c("  v%s" % info["version"], "gray"),
        c(fit(info["greeting"], R), "gray"),
        "",
        kv("模型", "%s · %s" % (info["model"], info["provider"])),
        kv("模式", "%s 模式（Shift+Tab 切换）" % info["mode"]),
        kv("会话", info["sid"] + ("  ·  " + info["session"] if info.get("session") else "")),
        kv("目录", info["cwd"]),
    ]
    rows = [""]
    n = max(len(logo), len(right))
    logo = logo + [" " * 16] * (n - len(logo))
    right = right + [""] * (n - len(right))
    for l_, r_ in zip(logo, right):
        rows.append(("  " + l_ + "  " if l_ else "  ") + r_)

    def section(title):
        return "  " + c(title, "violet", "bold") + " " + c("─" * max(4, W - 5 - dwidth(title)), "rule")

    news = _whats_new(info["version"])
    rows.append("")
    if news:
        rows.append(section("新功能"))
        rows += ["  " + c("• ", "blue") + c(fit(x, W - 6), "gray") for x in news]
        rows.append("  " + c("  /release-notes 看完整更新日志", "faint"))
    rows.append(section("上手"))
    tips = [("直接说要做什么", "Agent 自己读场景、建节点、查结果"),
            ("/", "命令和技能（Tab 补全）"),
            ("/houdini launch", "启动 Houdini 并连上"),
            ("/diff", "看最近一次文件 / 节点代码改动")]
    for k, v in tips:
        rows.append("  " + c(pad(k, 16), "blue") + c(fit(v, W - 20), "gray"))
    rows.append("")
    return rows


def style_dict():
    """输入框和状态栏的样式（prompt_toolkit 的类名 → 颜色）。"""
    return {
        "rule": P["rule"], "dim": P["faint"], "img": P["amber"],
        "mark": P["violet"] + " bold", "mark.plan": P["blue"] + " bold", "mark.ask": P["teal"] + " bold",
        "wire": P["rule"], "wire.warm": P["blue"], "wire.hot": P["violet"] + " bold", "spin.text": P["text"],
        "ask": P["amber"] + " bold", "ask.mark": P["amber"] + " bold",
        "bottom-toolbar": "noreverse bg:#1F2335 " + P["gray"], "bottom-toolbar.text": "",
        "bar": "bg:#1F2335 " + P["text"], "bar.dim": "bg:#1F2335 " + P["gray"], "bar.sep": "bg:#1F2335 " + P["rule"],
        "bar.ok": "bg:#1F2335 " + P["teal"], "bar.warn": "bg:#1F2335 " + P["amber"],
        "bar.err": "bg:#1F2335 " + P["rose"], "bar.off": "bg:#1F2335 " + P["rule"],
        "chip": "bg:" + P["violet"] + " #1A1B26 bold", "chip.plan": "bg:" + P["blue"] + " #1A1B26 bold",
        "chip.ask": "bg:" + P["teal"] + " #1A1B26 bold",
        "completion-menu": "bg:#1F2335",
        "completion-menu.completion": "bg:#1F2335 " + P["text"],
        "completion-menu.completion.current": "bg:#2F3549 " + P["violet"] + " bold",
        "completion-menu.meta.completion": "bg:#1F2335 " + P["gray"],
        "completion-menu.meta.completion.current": "bg:#2F3549 " + P["text"],
        "scrollbar.background": "bg:#1F2335", "scrollbar.button": "bg:" + P["rule"],
    }


# ------------------------------------------------------------------ 命令补全

class SlashCompleter(Completer):
    def __init__(self, commands):
        self.commands = commands          # callable -> [(name, desc)]

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text or "\n" in text:
            return
        key = text[1:].lower()
        for name, desc in self.commands():
            if name[1:].lower().startswith(key):
                yield Completion(name, start_position=-len(text), display=name, display_meta=desc)


# ------------------------------------------------------------------ 输入框

class PromptUI:
    """app 需要提供：status() -> dict、commands() -> [(name, desc)]、
    以及 on_line(text) / on_eof() / on_sigint() / on_mode(m) / on_stop()，后者都会被投递回主线程执行。"""

    WIRE = 5                         # 运行指示：一颗光点沿 5 格长的连线来回跑

    def __init__(self, app, post):
        self.app = app
        self.post = post                 # post(fn, *args)：在主线程执行
        self.ask = None                  # 正在问用户的问题提示（None = 普通输入）
        self.secret = False              # 输入 API Key 时不回显
        self.hint = PLACEHOLDERS[int(time.time()) % len(PLACEHOLDERS)]
        self._session = None
        self._loop = None
        self._ready = threading.Event()

    # ---------- 主线程调用 ----------
    def start(self):
        threading.Thread(target=self._thread, name="hagent-prompt", daemon=True).start()
        self._ready.wait(5)

    def refresh(self):
        s, loop = self._session, self._loop
        if s is not None and loop is not None and s.app.is_running:
            loop.call_soon_threadsafe(s.app.invalidate)

    # ---------- 画面 ----------
    def _wire(self):
        n = self.WIRE
        k = int(time.monotonic() * 8) % (2 * n - 2)
        pos = k if k < n else 2 * n - 2 - k
        parts = []
        for i in range(n):
            d = abs(i - pos)
            parts.append(("class:wire.hot", "●") if d == 0 else ("class:wire.warm", "•") if d == 1 else ("class:wire", "·"))
        return parts

    def _message(self):
        st = self.app.status()
        w = max(10, term.width() - 1)
        parts = []
        if st["running"]:
            secs = int(time.monotonic() - st["since"])
            el = "%ds" % secs if secs < 60 else "%d:%02d" % divmod(secs, 60)
            parts += self._wire() + [("", " "), ("class:spin.text", fit(st["activity"] or "思考中…", w - 24)),
                                     ("class:dim", "  %s · Esc 停止" % el), ("", NL)]
        parts += [("class:rule", "─" * w), ("", NL)]
        if self.ask:
            parts += [("class:ask", "? " + self.ask), ("", NL), ("class:ask.mark", "▸ ")]
        else:
            if st["images"]:
                parts.append(("class:img", "▣ %d 张图 " % st["images"]))
            mark = {"Plan": "class:mark.plan", "Ask": "class:mark.ask"}.get(st["mode"], "class:mark")
            parts += [(mark, "▸ ")]
        return FormattedText(parts)

    def _placeholder(self):
        if self.ask:
            return FormattedText([("class:dim", "回车提交，Ctrl+C 跳过")])
        if self.app.status()["running"]:
            return FormattedText([("class:dim", "运行中也可以继续说，模型下一步会读到")])
        return FormattedText([("class:dim", self.hint)])

    def _toolbar(self):
        """底部状态栏：整行底色，左边模式 / Houdini / 上下文，右边模型和推理强度。"""
        st = self.app.status()
        w = max(10, term.width() - 1)
        chip = {"Plan": "class:chip.plan", "Ask": "class:chip.ask"}.get(st["mode"], "class:chip")
        sep = ("class:bar.sep", "  │  ")
        left = [(chip, " %s " % {"Agent": "AGENT", "Plan": "PLAN", "Ask": "ASK"}.get(st["mode"], st["mode"])),
                ("class:bar.dim", " ⇧Tab"), sep,
                ("class:bar.ok" if st["houdini_ok"] else "class:bar.dim", "● " if st["houdini_ok"] else "○ "),
                ("class:bar" if st["houdini_ok"] else "class:bar.dim", fit(st["houdini"], 40))]
        ctx = st.get("ctx")
        if ctx is not None:
            n = 8
            k = int(round(min(1.0, ctx) * n))
            lvl = "class:bar.ok" if ctx < 0.6 else "class:bar.warn" if ctx < 0.85 else "class:bar.err"
            left += [sep, ("class:bar.dim", "上下文 "), (lvl, "▰" * k), ("class:bar.off", "▱" * (n - k)),
                     ("class:bar.dim", " %d%%" % round(ctx * 100))]
        if st["yes"]:
            left += [sep, ("class:bar.warn", "自动同意")]
        right = [("class:bar.dim", fit(st.get("model") or "", 34))]
        if st["effort"]:
            right += [("class:bar.dim", " · "), ("class:bar", st["effort"])]
        right += [("class:bar", " ")]
        used = sum(dwidth(t) for _, t in left + right)
        if used > w:                     # 太窄：先丢模型名
            right = [("class:bar", " ")]
            used = sum(dwidth(t) for _, t in left + right)
        return FormattedText(left + [("class:bar", " " * max(1, w - used))] + right)

    def _typing_command(self):
        """只有在输入 /命令 时才弹补全（也只在这时给补全菜单留出行数）。"""
        s = self._session
        t = s.default_buffer.text if s is not None else ""
        return t.startswith("/") and " " not in t and "\n" not in t

    # ---------- 按键 ----------
    def _keys(self):
        kb = KeyBindings()
        post = self.post

        @kb.add("s-tab")
        def _(e):
            if self.ask is None:
                st = self.app.status()
                nxt = MODES[(MODES.index(st["mode"]) + 1) % len(MODES)] if st["mode"] in MODES else "Agent"
                post(self.app.on_mode, nxt)

        @kb.add("escape", eager=True)
        def _(e):
            if self.app.status()["running"]:
                post(self.app.on_stop)
            elif e.current_buffer.text:
                e.current_buffer.reset()

        @kb.add("c-c")
        def _(e):
            if e.current_buffer.text and self.ask is None:
                e.current_buffer.reset()
            else:
                post(self.app.on_sigint)

        @kb.add("c-d")
        def _(e):
            if not e.current_buffer.text:
                e.app.exit(exception=EOFError)

        @kb.add("c-j")
        def _(e):
            e.current_buffer.insert_text("\n")

        @kb.add("tab")
        def _(e):
            buf = e.current_buffer
            if buf.complete_state:
                buf.complete_next()
            else:
                buf.start_completion(select_first=True)

        @kb.add("enter")
        def _(e):
            buf = e.current_buffer
            cs = buf.complete_state
            if cs and cs.completions:
                # 补全菜单开着：回车直接执行高亮的命令（没选就取第一个）；要带参数就先按 Tab
                buf.apply_completion(cs.current_completion or cs.completions[0])
            buf.validate_and_handle()

        return kb

    # ---------- 后台线程 ----------
    def _thread(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        style = Style.from_dict(style_dict())
        self._session = PromptSession(
            message=self._message, placeholder=self._placeholder, bottom_toolbar=self._toolbar,
            completer=SlashCompleter(self.app.commands), complete_while_typing=Condition(self._typing_command),
            key_bindings=self._keys(), style=style, multiline=True, wrap_lines=True,
            is_password=Condition(lambda: self.secret),
            refresh_interval=0.2, reserve_space_for_menu=8, include_default_pygments_style=False)
        # 多行输入框默认会撑满终端剩下的高度：让它只占内容（和补全菜单）需要的行数
        for w in self._session.app.layout.find_all_windows():
            if isinstance(w.content, BufferControl) and w.content.buffer is self._session.default_buffer:
                w.dont_extend_height = to_filter(True)
        # 输入框整场常驻：回车只把这一行交给主线程并清空，不退出重建。
        # （每次退出再重建，中间的空档里主线程写出的回复会让新输入框的光标定位错一行，画面错乱。）
        self._session.default_buffer.accept_handler = self._accept
        self._ready.set()
        with patch_stdout(raw=True):
            try:
                loop.run_until_complete(self._session.prompt_async(handle_sigint=False))
                self.post(self.app.on_eof)
            except EOFError:
                self.post(self.app.on_eof)
            except Exception as e:     # 终端出了意外：退回最朴素的读一行
                self.post(self.app.on_line_error, str(e))

    def _accept(self, buf):
        self.post(self.app.on_line, buf.text)
        return False                   # False：存进历史（↑ 可翻）并清空输入框


def can_use():
    """真正的终端才用输入框；管道 / 重定向 / TERM=dumb 时退回逐行读。"""
    import sys
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
