# -*- coding: utf-8 -*-
"""终端：UTF-8 / ANSI 颜色、宽度、行输入（读线程 + 粘贴合并 + Ctrl+C）。"""

import os
import re
import shutil
import sys
import threading
import time

_COLOR = True


def setup_console(color=None):
    """Windows 控制台切到 UTF-8 并打开 ANSI 转义；输出流统一 UTF-8。"""
    global _COLOR
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetConsoleOutputCP(65001)
            k.SetConsoleCP(65001)
            h = k.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 0x0004)   # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            pass
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if color is None:
        color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    _COLOR = bool(color)


_ANSI = re.compile(chr(27) + r"\[[0-9;]*m")

_CODES = {"dim": "2", "bold": "1", "italic": "3", "red": "31", "green": "32", "yellow": "33",
          "blue": "34", "magenta": "35", "cyan": "36", "gray": "90", "accent": "38;5;209"}


def c(text, *styles):
    if not _COLOR or not styles:
        return text
    return "\x1b[%sm%s\x1b[0m" % (";".join(_CODES[s] for s in styles), text)


def width():
    return max(40, min(shutil.get_terminal_size((100, 30)).columns, 160))


def dwidth(s):
    """终端里占的格数（中文等全角字符算两格，颜色转义不算）。"""
    from wcwidth import wcswidth, wcwidth
    s = _ANSI.sub("", str(s))
    w = wcswidth(s)
    return w if w >= 0 else sum(max(wcwidth(ch), 0) for ch in s)


def ljust(s, n):
    """按显示宽度左对齐（str.ljust 按字符数算，中文会错位）。"""
    return s + " " * max(0, n - dwidth(s))


def clip(text, n):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: max(0, n - 1)] + "…"


def indent(text, prefix):
    return "\n".join(prefix + ln for ln in str(text).splitlines())


class LineReader:
    """在后台线程读 stdin，一行一行交给 on_line（由调用方投递回主线程）。

    - 粘贴的多行文字（几十毫秒内连续到达）合并成一条消息；
    - 行尾的反斜杠 \\ 表示续行；
    - Ctrl+C 在 Windows 上会让 input() 抛 EOFError，靠 interrupted 时间戳区分真正的 EOF。
    """

    PASTE_GAP = 0.04

    def __init__(self, on_line, on_eof, merge_paste=True):
        self.on_line = on_line
        self.merge_paste = merge_paste
        self.on_eof = on_eof
        self.last_interrupt = 0.0
        self._buf = []
        self._lock = threading.Lock()
        self._timer = None

    def start(self):
        threading.Thread(target=self._loop, name="hagent-stdin", daemon=True).start()

    def _flush(self):
        with self._lock:
            text = "\n".join(self._buf)
            self._buf = []
            self._timer = None
        if text.endswith("\\"):
            with self._lock:
                self._buf = [text[:-1]]
            return
        self.on_line(text)

    def _loop(self):
        while True:
            try:
                line = sys.stdin.readline()
            except (EOFError, KeyboardInterrupt):
                line = None
            except Exception:
                line = None
            if not line:
                if time.monotonic() - self.last_interrupt < 1.0:
                    time.sleep(0.05)
                    continue
                self.on_eof()
                return
            if not self.merge_paste:
                self.on_line(line.rstrip("\r\n"))
                continue
            with self._lock:
                self._buf.append(line.rstrip("\r\n"))
                if self._timer is not None:
                    self._timer.cancel()
                self._timer = threading.Timer(self.PASTE_GAP, self._flush)
                self._timer.daemon = True
                self._timer.start()
