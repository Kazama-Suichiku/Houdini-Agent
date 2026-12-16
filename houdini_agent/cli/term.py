# -*- coding: utf-8 -*-
"""终端：UTF-8 / ANSI 颜色、宽度、行输入（读线程 + 粘贴合并 + Ctrl+C）。"""

import locale
import os
import re
import shutil
import sys
import threading
import time
import unicodedata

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


def decode_input(data):
    """管道 / 文件送进来的字节：先按 UTF-8（可带 BOM）或带 BOM 的 UTF-16 解，
    不是的话按系统代码页解（cmd 的 echo、PowerShell 5.1 的 Set-Content）。"""
    try:
        return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        return data.decode(locale.getencoding(), errors="replace")


def read_stdin():
    """读完整个标准输入。"""
    return sys.stdin.read() if sys.stdin.isatty() else decode_input(sys.stdin.buffer.read())


def _read_line():
    return sys.stdin.readline() if sys.stdin.isatty() else decode_input(sys.stdin.buffer.readline())


_ANSI = re.compile(chr(27) + r"\[[0-9;]*m")

# 配色（真彩色）：冷色调——青、天蓝、蓝、紫，错误用玫瑰红、提醒用琥珀。
# Windows Terminal / 新版 conhost / 常见 Linux 终端都支持 24 位颜色。
PALETTE = {
    "violet": "#BB9AF7",   # 品牌主色：提示符、模式、标题
    "blue": "#7AA2F7",     # 工具名
    "sky": "#7DCFFF",      # 代码、行内代码
    "teal": "#73DACA",     # 成功、新增、节点路径
    "rose": "#F7768E",     # 错误、删除
    "amber": "#E0AF68",    # 提醒、提问、修改
    "text": "#C0CAF5",     # 正文强调
    "gray": "#8089B3",     # 次要信息
    "faint": "#565F89",    # 很淡的框线、行号
    "rule": "#3B4261",     # 分隔线
    "bg.user": "#232637",  # 用户消息底色
    "bg.code": "#1C1F2E",  # 代码块底色
    "bg.add": "#1E3A36",   # diff 新增行底色
    "bg.del": "#3F2130",   # diff 删除行底色
}

_CODES = {"dim": "2", "bold": "1", "italic": "3", "underline": "4", "strike": "9",
          # 旧名字映射到新配色
          "accent": "violet", "green": "teal", "red": "rose", "yellow": "amber", "cyan": "sky",
          "magenta": "violet"}


def _sgr(style):
    if style.startswith("bg:"):
        h = PALETTE.get(style[3:], style[3:])
        return "48;2;%d;%d;%d" % _rgb(h)
    code = _CODES.get(style, style)
    if code in PALETTE:
        code = PALETTE[code]
    if code.startswith("#"):
        return "38;2;%d;%d;%d" % _rgb(code)
    return code


def _rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def c(text, *styles):
    """上色：styles 可以是 bold / dim / italic / underline / strike、配色名、#RRGGBB、bg:配色名 或 bg:#RRGGBB。"""
    if not _COLOR or not styles or text == "":
        return text
    return "[%sm%s[0m" % (";".join(_sgr(s) for s in styles), text)


def gradient(text, start, end, *styles):
    """逐字渐变色（标题用）。"""
    if not _COLOR:
        return text
    a, b = _rgb(PALETTE.get(start, start)), _rgb(PALETTE.get(end, end))
    n = max(1, len(text) - 1)
    out = []
    for i, ch in enumerate(text):
        col = "#%02X%02X%02X" % tuple(int(a[k] + (b[k] - a[k]) * i / n) for k in range(3))
        out.append(c(ch, col, *styles))
    return "".join(out)


def strip_ansi(s):
    return _ANSI.sub("", str(s))


def width():
    return max(40, min(shutil.get_terminal_size((100, 30)).columns, 160))


def cwidth(ch):
    """一个字符在终端里占几格：东亚宽字符 / 全角 2 格，组合符号和零宽字符 0 格，其余 1 格。"""
    o = ord(ch)
    if o < 0x300:
        return 1 if o >= 0x20 else 0
    if unicodedata.combining(ch) or o in (0x200B, 0x200C, 0x200D, 0xFE0F, 0xFE0E):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def dwidth(s):
    """终端里占的格数（中文等全角字符算两格，颜色转义不算）。"""
    return sum(cwidth(ch) for ch in _ANSI.sub("", str(s)))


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
                line = _read_line()
            except (EOFError, KeyboardInterrupt):
                line = None
            except Exception as e:
                print("读取输入失败：%s" % e, file=sys.stderr)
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
