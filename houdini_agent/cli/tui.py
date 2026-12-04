# -*- coding: utf-8 -*-
"""交互模式的终端界面：启动时的欢迎面板 + 常驻在底部的输入框。

输入框用 prompt_toolkit，跑在后台线程自己的 asyncio 循环里（主线程是 Qt 事件循环）。
patch_stdout 让主线程写出的回复显示在输入框上方，输入框始终留在最底下：

    ✻ 思考中… (12s · Esc 停止)            ← 运行中才有
    ────────────────────────────────────
    ❯ 输入…                               ← 占位提示 / 正在回答的问题
    ────────────────────────────────────
    ⏵⏵ Agent 模式 (Shift+Tab 切换) · ● Houdini 21.0     ● high · /effort

按键：Enter 发送，Ctrl+J 换行（粘贴多行原样保留），Tab 补全命令，Shift+Tab 切换模式，
Esc 停止回复，Ctrl+C 清空输入 / 停止 / 连按两次退出，空输入时 Ctrl+D 退出。
"""

import asyncio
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
from wcwidth import wcwidth

from . import term
from .term import c, dwidth

ACCENT = "#e8784f"

# 品牌标志（五片叶片的涡旋），由 tools/make_app_icon.py 的同一份几何按半格字符采样
MARK = [
    "     ▄██▄▄     ",
    "    ██▀   ▄▄   ",
    "██  ██  ██████ ",
    "██▄  ▀  ▀   ▀█ ",
    "▀████▀  ▀██▄ ▀ ",
    " ▄    ██  ███  ",
    " ▀█████▀ ▄██▀  ",
    "   ▀▀▀  ▀▀▀    ",
]

PLACEHOLDERS = [
    "试试「检查 /obj 下所有报错并修好」",
    "试试「做一块带裂缝和苔藓的程序化石墙」",
    "试试「把选中的模型减面到 5 万面并展 UV」",
    "试试「解释一下这个 VEX wrangle 在做什么」",
]

MODES = ("Agent", "Plan", "Ask")


# ------------------------------------------------------------------ 宽度工具（中文占两格）

def fit(text, n):
    """纯文本截到 n 格宽，超出用 … 结尾。"""
    text = " ".join(str(text or "").split())
    if dwidth(text) <= n:
        return text
    out, w = "", 0
    for ch in text:
        cw = max(wcwidth(ch), 0)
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
    """info: version, greeting, model, provider, mode, sid, cwd, session。返回要输出的行。"""
    W = min(term.width(), 112)
    b = lambda s: c(s, "accent")
    title = " Houdini Agent v%s " % info["version"]
    top = b("╭───") + c(title, "accent", "bold") + b("─" * max(0, W - 5 - dwidth(title)) + "╮")
    bottom = b("╰" + "─" * (W - 2) + "╯")

    two = W >= 76
    L = max(34, (W - 7) * 9 // 20) if two else W - 4
    R = W - 7 - L

    left = ["", c(info["greeting"], "bold"), ""]
    left += [c(m, "accent") for m in MARK]
    left += ["", c(fit("%s · %s" % (info["model"], info["provider"]), L), "gray"),
             c(fit("%s 模式 · 会话 %s" % (info["mode"], info["sid"]), L), "gray"),
             c(fit(info["cwd"], L), "gray")]
    left = [pad(s, L, "center") for s in left]

    rows = []
    if two:
        right = [c("上手提示", "accent", "bold"),
                 fit("直接说要做什么，Agent 自己读场景、建节点、查结果", R),
                 fit("输入 / 再按 Tab 补全命令，Shift+Tab 切换模式", R),
                 fit("/houdini launch 启动 Houdini · /skills 看技能", R),
                 c("─" * R, "gray"),
                 c("新功能", "accent", "bold")]
        right += [fit(x, R) for x in _whats_new(info["version"])]
        right += [c("/release-notes 查看完整更新日志", "gray")]
        if info.get("session"):
            right += ["", c(fit("接着会话：" + info["session"], R), "gray")]
        n = max(len(left), len(right) + 1)
        left += [" " * L] * (n - len(left))
        right = [""] + right + [""] * (n - len(right) - 1)
        for l_, r_ in zip(left, right):
            rows.append(b("│") + " " + l_ + " " + b("│") + " " + pad(r_, R) + " " + b("│"))
    else:
        for l_ in left:
            rows.append(b("│") + " " + l_ + " " + b("│"))
    return [top] + rows + [bottom]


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

    SPIN = "✻✳✶✢·✢✶✳"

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
    def _rule(self):
        return ("class:rule", "─" * max(10, term.width() - 1))

    def _message(self):
        st = self.app.status()
        parts = []
        if st["running"]:
            secs = int(time.monotonic() - st["since"])
            sp = self.SPIN[int(time.monotonic() * 6) % len(self.SPIN)]
            parts += [("class:spin", sp + " "), ("class:spin.text", st["activity"] or "思考中…"),
                      ("class:dim", " (%ds · Esc 停止)" % secs), ("", "\n")]
        parts += [self._rule(), ("", "\n")]
        if self.ask:
            parts += [("class:ask", "? " + self.ask), ("", "\n"), ("class:ask.mark", "❯ ")]
        else:
            tag = {"Plan": [("class:plan", "[Plan] ")], "Ask": [("class:askmode", "[Ask] ")]}.get(st["mode"], [])
            if st["images"]:
                tag.append(("class:img", "[%d 张图] " % st["images"]))
            parts += tag + [("class:mark", "❯ ")]
        return FormattedText(parts)

    def _placeholder(self):
        if self.ask:
            return FormattedText([("class:dim", "回车提交，Ctrl+C 跳过")])
        if self.app.status()["running"]:
            return FormattedText([("class:dim", "运行中也可以继续说，模型下一步会读到")])
        return FormattedText([("class:dim", self.hint)])

    def _toolbar(self):
        st = self.app.status()
        w = max(10, term.width() - 1)
        left = [("class:mode", "⏵⏵ %s 模式" % st["mode"]), ("class:dim", " (Shift+Tab 切换)"),
                ("class:dim", " · "),
                ("class:ok" if st["houdini_ok"] else "class:dim", "● " if st["houdini_ok"] else "○ "),
                ("class:dim", st["houdini"])]
        if st["yes"]:
            left += [("class:dim", " · "), ("class:warn", "自动同意 ON")]
        right = [("class:accent", "● "), ("class:dim", "%s · /effort" % st["effort"])] if st["effort"] else []
        used = sum(dwidth(t) for _, t in left + right)
        gap = [("", " " * max(2, w - used))] if right else []
        return FormattedText([self._rule(), ("", "\n")] + left + gap + right)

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
        style = Style.from_dict({
            "rule": "#5f5f5f", "mark": ACCENT + " bold", "accent": ACCENT, "dim": "#8a8a8a",
            "spin": ACCENT, "spin.text": ACCENT, "mode": "#c9a0ff", "plan": "#c9a0ff", "askmode": "#5fd7d7",
            "img": "#d7d75f", "ok": "#5fd75f", "warn": "#d7d75f", "ask": "#d7d75f bold", "ask.mark": "#d7d75f bold",
            "bottom-toolbar": "noreverse bg:default", "bottom-toolbar.text": "",
            "completion-menu.completion": "bg:#303030 #d0d0d0",
            "completion-menu.completion.current": "bg:" + ACCENT + " #ffffff",
            "completion-menu.meta.completion": "bg:#262626 #8a8a8a",
            "completion-menu.meta.completion.current": "bg:" + ACCENT + " #ffffff",
        })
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
