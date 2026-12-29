# -*- coding: utf-8 -*-
"""Houdini Agent 命令行版。

终端里跑的是桌面版同一个 Controller（不开窗口）：同样的模型与登录、Agent / Ask / Plan 模式、
计划确认、执行前确认、检查点与撤销、Skill、Meshy、Unreal 插件、长期记忆、会话记录
（和桌面版共用，两边都能接着聊）。对话行经 WebBridge 拿到，与网页前端是同一份数据。
"""

import argparse
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

from . import mdterm, term
from .render import user_block
from .term import c, clip

DESCRIPTION = "Houdini Agent 命令行版：在终端里让 Agent 操作 Houdini / Unreal / Unity / Blender。"
DESCRIPTION_EN = "Houdini Agent CLI: use an agent to operate Houdini / Unreal / Unity / Blender from your terminal."

EPILOG = """常用：
  hagent                         进入交互模式（新会话）
  hagent -c                      接着上一次的会话
  hagent -r <会话ID>             打开指定会话
  hagent -p "检查 /obj 下的报错"  执行一条消息后退出（适合脚本）
  hagent -p "..." --mode Ask --output json
  hagent tool <工具名> '<JSON>'   不经过 AI，直接调用一个工具（Claude Code、Codex 等也能这样用）
  hagent skills / hagent skill <名字>   列出 / 阅读 Skill
  hagent py "print(hou.hipFile.path())"
交互模式里输入 /help 查看全部命令。"""
EPILOG_EN = """Common examples:
  hagent                         start an interactive session
  hagent -c                      continue the last session
  hagent -r <SESSION_ID>         resume a session (ID prefixes are accepted)
  hagent -p "check /obj for errors"  send one message and exit (useful in scripts)
  hagent -p "..." --mode Ask --output json
  hagent tool <TOOL> '<JSON>'    call a tool directly, without AI (also from Claude Code, Codex and so on)
  hagent skills / hagent skill <NAME>   list / read skills
  hagent py "print(hou.hipFile.path())"
Type /help in interactive mode to list all commands."""


HELP_ROWS = [
    ("对话", ""),
    ("/clear", "开始新会话（旧的保留在列表里）"),
    ("/sessions", "列出会话"), ("/resume [编号|ID]", "切换到以前的会话"),
    ("/fork", "从这里分叉出新会话"), ("/rename <名字>", "重命名会话"), ("/delete [编号]", "删除会话"),
    ("/regenerate", "重新生成最后一条回复"), ("/continue", "让它接着写"),
    ("/rewind [n]", "回到倒数第 n 条你的消息之前（场景改动一起撤回）"),
    ("/queue <消息>", "运行中排队，这轮结束后再发"), ("/stop", "停止当前回复（同 Ctrl+C）"),
    ("/find <文字>", "在当前会话里查找"), ("/copy [n]", "复制倒数第 n 条回复"), ("/export", "导出对话"),
    ("模式与模型", ""),
    ("/agent /ask /plan [消息]", "切换模式（可顺带发消息）"),
    ("/provider [名字]", "查看 / 切换供应商"), ("/model [名字]", "查看 / 切换模型"),
    ("/effort [强度]", "推理强度"), ("/login [codex|claude|antigravity]", "订阅账号登录"),
    ("/logout", "退出订阅登录"), ("/key [供应商]", "填写 API Key（meshy 也可以）"),
    ("场景", ""),
    ("/houdini", "Houdini 实例：列表 / use <编号> / launch / refresh"),
    ("/diff [n]", "完整显示最近 n 处文件 / 节点代码改动"),
    ("/keep [#id|all]", "保留节点改动"), ("/undo [#id|all]", "撤销节点改动"),
    ("/image <路径>", "给下一条消息附图"), ("/paste", "附剪贴板里的图片"), ("/images clear", "清空附图"),
    ("/init", "分析场景，写项目说明"), ("/recap", "一句话总结进度"),
    ("工具与资料", ""),
    ("/skills", "列出 Skill；/<skill名> [要求] 直接按 Skill 做"),
    ("/memory [on|off]", "长期记忆"), ("/permissions [on|off]", "执行前确认"),
    ("/yes [on|off]", "本次运行自动同意确认（命令行专用）"),
    ("/tasks", "后台任务"), ("/library", "Meshy 资产库"), ("/meshy", "Meshy 账号与余额"),
    ("/watch", "定时任务"), ("/context", "上下文与 Token 用量"), ("/compact", "压缩上下文"),
    ("其它", ""),
    ("/status", "版本、模型、连接、设置"), ("/lang zh|en", "界面语言"), ("/verbose", "显示 / 隐藏细节"), ("/release-notes", "这个版本的更新日志"),
    ("/update", "检查新版本"), ("/feedback <内容>", "发送反馈"), ("/exit", "退出"),
]

HELP_ROWS_EN = [
    ("Conversation", ""),
    ("/clear", "Start a new session (the old one stays in the list)"),
    ("/sessions", "List sessions"), ("/resume [INDEX|ID]", "Switch to an earlier session"),
    ("/fork", "Fork a new session from here"), ("/rename <NAME>", "Rename the session"),
    ("/delete [INDEX]", "Delete a session"),
    ("/regenerate", "Regenerate the last reply"), ("/continue", "Continue the last reply"),
    ("/rewind [n]", "Go back before your nth-last message (also reverts scene edits)"),
    ("/queue <MESSAGE>", "Queue a message while a reply is running"),
    ("/stop", "Stop the current reply (same as Ctrl+C)"),
    ("/find <TEXT>", "Search this session"), ("/copy [n]", "Copy the nth-last reply"),
    ("/export", "Export the conversation"),
    ("Modes and models", ""),
    ("/agent /ask /plan [MESSAGE]", "Switch mode (optionally send a message)"),
    ("/provider [NAME]", "Show or switch provider"), ("/model [NAME]", "Show or switch model"),
    ("/effort [LEVEL]", "Set reasoning effort"),
    ("/login [codex|claude|antigravity]", "Sign in with a subscription account"),
    ("/logout", "Sign out of the subscription account"),
    ("/key [PROVIDER]", "Set an API key (also supports Meshy)"),
    ("Scene", ""),
    ("/houdini", "Houdini instances: list / use <INDEX> / launch / refresh"),
    ("/diff [n]", "Show the latest n file or node-code changes in full"),
    ("/keep [#id|all]", "Keep node changes"), ("/undo [#id|all]", "Revert node changes"),
    ("/image <PATH>", "Attach an image to your next message"),
    ("/paste", "Attach an image from the clipboard"), ("/images clear", "Clear attached images"),
    ("/init", "Inspect the scene and write project notes"), ("/recap", "Summarize progress in one sentence"),
    ("Tools and resources", ""),
    ("/skills", "List skills; run /<skill-name> [REQUEST] to use one directly"),
    ("/memory [on|off]", "Long-term memory"), ("/permissions [on|off]", "Confirm before execution"),
    ("/yes [on|off]", "Automatically approve confirmations for this CLI run only"),
    ("/tasks", "Background tasks"), ("/library", "Meshy asset library"),
    ("/meshy", "Meshy account and balance"), ("/watch", "Scheduled tasks"),
    ("/context", "Context and token usage"), ("/compact", "Compact context"),
    ("Other", ""),
    ("/status", "Version, model, connection, and settings"),
    ("/lang zh|en", "Interface language"), ("/verbose", "Show or hide details"),
    ("/release-notes", "Show release notes"), ("/update", "Check for updates"),
    ("/feedback <MESSAGE>", "Send feedback"), ("/exit", "Exit"),
]


def _language() -> str:
    from houdini_agent.utils.lang import get_language

    return get_language()


def help_rows(language: str | None = None) -> list[tuple[str, str]]:
    """Return interactive help rows in the saved interface language."""
    selected = language or _language()
    return HELP_ROWS_EN if selected == "en" else HELP_ROWS


# --------------------------------------------------------------------------------------
# 参数
# --------------------------------------------------------------------------------------

def build_parser(language: str | None = None):
    language = language or _language()
    en = language == "en"
    ap = argparse.ArgumentParser(prog="hagent", description=DESCRIPTION_EN if en else DESCRIPTION,
                                 epilog=EPILOG_EN if en else EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--print", dest="prompt", metavar="MESSAGE" if en else "消息",
                    help="Send one message, print the reply, and exit (- reads from stdin)" if en else
                    "非交互：发送这条消息，输出回复后退出（- 表示从标准输入读）")
    ap.add_argument("-c", "--continue", dest="cont", action="store_true",
                    help="Continue the most recent session" if en else "接着最近一次的会话")
    ap.add_argument("-r", "--resume", metavar="SESSION_ID" if en else "会话ID",
                    help="Open a session by ID or ID prefix; see /sessions" if en else
                    "打开指定会话（ID 前缀即可，见 /sessions）")
    ap.add_argument("--mode", choices=("Agent", "Ask", "Plan"),
                    help="Mode (default: Agent)" if en else "模式（默认 Agent）")
    ap.add_argument("--provider", help="Show or select a provider; see /provider" if en else "供应商（见 /provider）")
    ap.add_argument("--model", help="Show or select a model; see /model" if en else "模型（见 /model）")
    ap.add_argument("--effort", help="Reasoning effort" if en else "推理强度")
    ap.add_argument("--image", action="append", default=[], metavar="PATH" if en else "路径",
                    help="Attach an image to the message (may be repeated)" if en else
                    "随消息附一张图片（可重复）")
    ap.add_argument("-y", "--yes", action="store_true",
                    help="Approve execution and plans automatically (batch mode denies by default)" if en else
                    "自动同意执行前确认和计划（非交互模式下不加则一律拒绝）")
    ap.add_argument("--output", choices=("text", "json", "stream-json"), default="text",
                    help="Output format for batch mode" if en else "非交互模式的输出格式")
    ap.add_argument("--wait-houdini", type=float, default=None, metavar="SECONDS" if en else "秒",
                    help="In batch mode, wait this many seconds for Houdini to connect (default: 15 if open)" if en else
                    "非交互模式：发消息前最多等 Houdini 连上多少秒（默认：Houdini 开着就等 15 秒）")
    ap.add_argument("-v", "--version", action="store_true", help="Show version" if en else "显示版本")
    ap.add_argument("--verbose", action="store_true",
                    help="Show full reasoning, tool results, and executed code" if en else
                    "显示思考全文、工具结果详情和执行的代码")
    ap.add_argument("--no-color", action="store_true", help="Disable colored output" if en else "不输出颜色")
    ap.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)   # 构建脚本检查打包产物
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("instances", help="List online Houdini instances and connected Unreal, Unity and Blender (JSON)" if en else
                   "列出在线的 Houdini 实例，以及连着的 Unreal、Unity、Blender（JSON）")
    sub.add_parser("context", help="Show the current scene context (JSON)" if en else "当前场景上下文（JSON）")
    ts = sub.add_parser("tools", help="List tools, or show one tool's parameters" if en else "列出工具；给出工具名时显示它的参数")
    ts.add_argument("name", nargs="?", default="", help="Tool name" if en else "工具名")
    ts.add_argument("--app", choices=("houdini", "unreal", "unity", "blender", "general"),
                    help="Only this app's tools; general lists Meshy, memory, background jobs and so on" if en else
                    "只列这个软件的工具；general 是 Meshy、记忆、后台任务等")
    mc = sub.add_parser("mcp", help="Run as an MCP server (stdio) for Claude Code, Codex and other agents" if en else
                        "作为 MCP 服务器（stdio）运行，给 Claude Code、Codex 等 Agent 用")
    mc.add_argument("--app", action="append", default=[], choices=("houdini", "unreal", "unity", "blender"),
                    help="Only offer this app's tools plus the general ones (may be repeated)" if en else
                    "只提供这个软件的工具和通用工具（可重复）")
    sub.add_parser("skills", help="List skills" if en else "列出 Skill")
    sk = sub.add_parser("skill", help="Print a skill, or one of its reference files" if en else "输出一份 Skill，或它的一个参考文件")
    sk.add_argument("name", help="Skill name" if en else "Skill 名")
    sk.add_argument("resource", nargs="?", default="", help="Reference file, such as references/NODES.md" if en else
                    "参考文件，例如 references/NODES.md")
    sub.add_parser("update", help="Update to the latest version (npm, one-line installer, Scoop, or desktop app)" if en else
                   "更新到最新版本（按安装方式：npm、一行命令安装、Scoop、桌面版）")
    t = sub.add_parser("tool", help="Call a tool directly, without AI" if en else "直接调用一个工具，不经过 AI")
    t.add_argument("name")
    t.add_argument("args", nargs="?", default="", help="JSON object or @FILE" if en else "JSON 对象，或 @文件")
    py = sub.add_parser("py", help="Run Python in Houdini (execute_python)" if en else "在 Houdini 里执行 Python（execute_python）")
    py.add_argument("code", help="Code or @FILE" if en else "代码，或 @文件")
    comp = sub.add_parser("completion", help="Print a shell tab-completion script" if en else "输出 shell 的 Tab 补全脚本")
    comp.add_argument("shell", choices=("powershell", "bash"))
    for p in (sub.choices["context"], t, py):
        p.add_argument("--port", type=int, help="Bridge port (default: most recently started instance)" if en else
                       "Bridge 端口（默认：最近启动的实例）")
        p.add_argument("--timeout", type=float, default=180.0,
                       help="Timeout for one request, in seconds" if en else "单次请求超时秒数")
    return ap


def app_version():
    try:
        from houdini_agent.meshy.telemetry import app_version as _v
        return _v()
    except Exception:
        return "?"


def self_test():
    """导入所有按需加载的模块并确认插件都在：打包漏掉依赖时在构建阶段就失败，而不是用户一打开就崩。"""
    from houdini_agent import plugins
    from houdini_agent.ui import controller  # noqa: F401
    from houdini_agent.utils import textdiff
    from . import direct, headless, mcp_server, mdterm, render, tui  # noqa: F401
    # 排版要用到的标准库（unicodedata 是扩展模块、difflib 只被 lib/ 里的代码引用）真的能跑
    mdterm.diff_block("x.py", textdiff.unified("a", "中文"))
    tui.mark_lines(4)
    found = [p.id for p in plugins.all_plugins()]
    if not {"unreal", "unity", "blender"} <= set(found):
        print("plugins missing: %r" % found)
        return 1
    broken = [p.id for p in plugins.all_plugins() if p.tools and plugins.tool_module(p.id) is None]
    if broken:
        print("plugin tools failed to load: %r" % broken)
        return 1
    print("imports ok")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--update"]:            # 习惯写法，等同 hagent update
        argv = ["update"]
    term.setup_console()                # 先切 UTF-8：--help 和参数错误在 parse_args 里就打印了
    a = build_parser().parse_args(argv)
    if a.no_color:
        term.setup_console(color=False)
    if a.version:
        print("Houdini Agent CLI %s" % app_version())
        return 0
    if a.self_test:
        return self_test()
    if a.cmd == "update":
        from . import update
        return update.run()
    if a.cmd == "completion":
        from . import completion
        sys.stdout.write(completion.script(a.shell, build_parser()))
        return 0
    if a.cmd == "mcp":
        from . import mcp_server
        return mcp_server.run(a.app)
    if a.cmd:
        from . import direct
        return direct.run(a)
    if a.prompt == "-":
        a.prompt = term.read_stdin()
    return App(a).run()


# --------------------------------------------------------------------------------------
# 运行时
# --------------------------------------------------------------------------------------

def _k(n):
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return "0"
    return "%.1fk" % (n / 1000.0) if n >= 1000 else str(n)


class App:
    def __init__(self, args):
        self.a = args
        self.batch = args.prompt is not None
        self.auto_yes = bool(args.yes)
        self.verbose = bool(args.verbose)
        self.exit_code = 0
        self.pending = []            # 等用户回答的交互：[(kind, data)]
        self.cur = None              # 正在问的那个
        self.prompt_shown = False
        self.mid_line = False
        self.last_sigint = 0.0
        self.sent = False
        self.ready = False
        self.final_text = ""
        self.stream_events = []
        self._picked = None
        self._sub_msg = ""
        # stdin 不是终端（脚本 / 管道喂进来）：一行一行按顺序执行，每条等上一轮跑完，读完就退出
        self.scripted = not self.batch and not sys.stdin.isatty()
        self.inbox = []
        self.go = False
        self.eof_seen = False
        self.tui = None              # 交互终端里的底部输入框（tui.PromptUI）
        self._partial = ""           # 输入框模式下还没凑满一行的输出
        self._run_since = time.monotonic()
        self._ctx_pct = None         # 上下文占用比例（状态栏）
        self._ctx_at = 0.0

    # ---------------- 输出 ----------------
    def out(self, text="", end="\n"):
        if self.batch and self.a.output != "text":
            return
        if self.tui is not None:
            # 输入框常驻底部，回复写在它上方：只能整行输出，半行先攒着
            buf = self._partial + text + end
            head, sep, self._partial = buf.rpartition("\n")
            if sep:
                # 输入框运行时 Windows 控制台关掉了「换行自动回到行首」：每行显式回车
                sys.stdout.write(head.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n")
                sys.stdout.flush()
            self.mid_line = bool(self._partial)
            return
        if self.prompt_shown:
            sys.stdout.write("\r\x1b[K" if term._COLOR else "\n")
            self.prompt_shown = False
        sys.stdout.write(text + end)
        sys.stdout.flush()
        self.mid_line = not (text + end).endswith("\n")

    def note(self, text, style="gray"):
        line = c("  " + text, style)
        if self.tui is not None and self._partial:
            # 正文还有半行没写出去：提示先插在上面，那半行留着接着写，不把一句话截成两段
            sys.stdout.write(line + "\r\n")
            sys.stdout.flush()
            return
        if self.mid_line:
            self.out("")
        self.out(line)

    def show_prompt(self):
        if self.tui is not None:
            if self.mid_line:
                self.out("")
            self.tui.refresh()
            return
        if self.batch or self.scripted or self.prompt_shown:
            return
        if self.mid_line:
            self.out("")
        mode = self.ctl._mode
        tag = {"Agent": "", "Ask": c("[Ask] ", "cyan"), "Plan": c("[Plan] ", "magenta")}.get(mode, "")
        imgs = len(self.ctl._pending_images)
        tag += c("[%d 张图] " % imgs, "yellow") if imgs else ""
        sys.stdout.write("\n" + tag + c("▸ ", "accent", "bold"))
        sys.stdout.flush()
        self.prompt_shown = True

    # ---------------- 启动 ----------------
    def run(self):
        os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false;qt.qpa.*=false")
        # Linux 上 SSH / 服务器里没有图形界面：Qt 用离屏平台（命令行版不开任何窗口）
        if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtWidgets import QApplication

        self.qt = QApplication.instance() or QApplication(["hagent"])
        self.qt.setQuitOnLastWindowClosed(False)
        self._quiet_internal_prints()

        from houdini_agent.ui.controller import Controller
        from houdini_agent.ui.controller_shared import ChatModel
        from houdini_agent.ui.houdini_coordinator import HoudiniCoordinator
        from houdini_agent.ui.web_bridge import WebBridge
        from .render import Renderer

        self.model = ChatModel()
        self.ctl = Controller(self.model)
        self.ctl.VIDEO_PREVIEW = False      # 终端放不了视频：只列出文件
        try:
            self.ctl.restore()
        except Exception:
            pass
        self.renderer = Renderer(self.out, self.on_interact, verbose=self.verbose)
        self.bridge = WebBridge(self.ctl, self.model)
        self.bridge.event.connect(self.on_event)
        self._wire_signals()

        repo_root = Path(__file__).resolve().parents[2]
        self.coord = HoudiniCoordinator(self.qt, self.ctl, repo_root, pick=self._pick_install, hint_bridge=False)
        self.ctl.requestOpenHoudini.connect(self._hint_open_houdini, Qt.QueuedConnection)
        self.ctl.requestLaunchAnotherHoudini.connect(self.coord.launch_another, Qt.QueuedConnection)
        self.ctl.houdiniEnabledChanged.connect(self.coord.set_enabled, Qt.QueuedConnection)
        self.coord.sessionAttached.connect(self._on_backend_ready)

        if not self._select_session():
            return 1
        bad = self._apply_overrides()
        if bad and self.batch:
            # 非交互：参数不对就不发送，免得用错的模型花钱还得到看似正常的回答
            for msg in bad:
                print("错误：" + msg, file=sys.stderr)
            self._shutdown()
            return 2
        if bad:
            self.exit_code = 2

        # Ctrl+C：Qt 事件循环里 Python 拿不到控制权，定时器让信号处理函数有机会执行
        signal.signal(signal.SIGINT, lambda *_: self._on_sigint())
        tick = QTimer(self.qt)
        tick.setInterval(150)
        tick.timeout.connect(self._pump)
        tick.start()
        self._tick = tick

        self._banner()
        QTimer.singleShot(0, self.coord.start)
        if self.batch:
            self.qt.aboutToQuit.connect(self._batch_finish)
        elif self.scripted or not self._start_tui():
            self._start_line_reader()
        code = self.qt.exec()
        self._shutdown()
        return self.exit_code or code

    def _start_line_reader(self):
        from .term import LineReader
        self.reader = LineReader(self._line_from_thread, self._eof_from_thread, merge_paste=not self.scripted)
        self._line_sig.connect(self._on_input)
        self._eof_sig.connect(self._on_eof)
        self.reader.start()
        self.show_prompt()

    def _start_tui(self):
        try:
            from . import tui
            if not (term._COLOR and tui.can_use()):
                return False
            self.tui = tui.PromptUI(self, self._post)
            self.tui.start()
            return True
        except Exception as e:
            self.tui = None
            self.note("输入框启动失败，改用逐行输入：%s" % e, "yellow")
            return False

    def _post(self, fn, *args):
        """从输入框线程把调用投递回主线程（Qt 事件循环）。"""
        self._call_sig.emit((fn, args))

    # ---------------- 输入框要的状态与回调（tui.PromptUI 调用） ----------------
    def status(self):
        ctl = self.ctl
        coord = getattr(self, "coord", None)
        ok = bool(coord and coord.connected)
        label = "Houdini 已连接"
        if ok:
            try:
                label = (ctl.inspectorState() or {}).get("instanceLabel") or label
            except Exception:
                pass
        try:
            effort = ctl._current_effort()
        except Exception:
            effort = ""
        return {"running": bool(ctl._running), "since": self._run_since, "activity": self.renderer.activity,
                "mode": ctl._mode, "images": len(ctl._pending_images), "houdini_ok": ok,
                "houdini": label if ok else "Houdini 未连接", "effort": effort, "yes": self.auto_yes,
                "ctx": self._ctx_pct, "model": ctl._model_name}

    def _refresh_ctx(self, force=False):
        """状态栏的上下文占用：主线程里算（tokenStats 要读会话），最多 3 秒一次。"""
        now = time.monotonic()
        if not force and now - self._ctx_at < 3.0:
            return
        self._ctx_at = now
        try:
            if self.ctl._session is not None:
                self._ctx_pct = float((self.ctl.tokenStats() or {}).get("ctx_pct") or 0.0)
        except Exception:
            pass
        if self.tui is not None:
            self.tui.refresh()

    def commands(self):
        if getattr(self, "_cmd_cache", None) is None:
            out = []
            for k, v in help_rows():
                for tok in k.split():
                    if tok.startswith("/") and v:
                        out.append((tok, v))
            try:
                out += [(r["cmd"], r["desc"]) for r in self.ctl._slash_table() if r["kind"] == "skill"]
            except Exception:
                pass
            self._cmd_cache = out
        return self._cmd_cache

    def on_mode(self, m):
        if self.ctl.setMode(m):
            self.tui.refresh()

    def on_stop(self):
        if self.ctl._running:
            self.ctl.stop()
            self.note("正在停止…", "yellow")

    def on_sigint(self):
        self._on_sigint()

    def on_eof(self):
        self.quit()

    def on_line_error(self, msg):
        self.tui = None
        self.note("输入框出错，改用逐行输入：%s" % msg, "yellow")
        self._start_line_reader()

    def _quiet_internal_prints(self):
        """桌面版内部的调试 print 写进日志文件，不刷到终端里（-v 时照常显示）。"""
        if self.verbose:
            return
        try:
            from houdini_agent.utils.app_dirs import data_root
            p = data_root() / "cli.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            self._log = open(p, "a", encoding="utf-8", buffering=1)
        except Exception:
            self._log = open(os.devnull, "w", encoding="utf-8")
        import builtins
        real_print = builtins.print

        def _print(*args, **kw):
            if kw.get("file") not in (None, sys.stdout):
                return real_print(*args, **kw)
            kw["file"] = self._log
            return real_print(*args, **kw)
        builtins.print = _print
        self._real_print = real_print

    def _wire_signals(self):
        from PySide6.QtCore import QObject, Signal

        class _Relay(QObject):
            line = Signal(str)
            eof = Signal()
            call = Signal(object)
        self._relay = _Relay()
        self._call_sig = self._relay.call
        self._call_sig.connect(lambda fa: fa[0](*fa[1]))
        self._line_sig = self._relay.line
        self._eof_sig = self._relay.eof
        ctl = self.ctl
        ctl.toast.connect(lambda m: self.note("· " + str(m)))
        ctl.openInfoDialog.connect(self._info)
        ctl.openConfirmDialog.connect(lambda title, body, token: self.ask("dialog", {"title": title, "body": body, "token": token}))
        ctl.openApiKeyDialog.connect(lambda provider: self.ask("apikey", {"provider": provider}))
        ctl.openSubscriptionDialog.connect(lambda: self.cmd_login(""))
        ctl.openTokenDialog.connect(self.cmd_context)
        ctl.openSkillsDialog.connect(lambda: self.cmd_skills(""))
        ctl.openMemoryDialog.connect(lambda: self.cmd_memory(""))
        ctl.openSettingsDialog.connect(lambda: self.cmd_status(""))
        ctl.prefillComposer.connect(lambda t: self.note("建议的下一句：" + str(t), "cyan"))
        ctl.planConfirmFailed.connect(lambda e: self.note("计划执行失败：" + str(e), "red"))
        ctl.subscriptionChanged.connect(self._on_sub_changed)
        ctl.runningChanged.connect(self._on_running_changed)
        ctl.feedbackResult.connect(lambda ok, msg: self.note(str(msg), "green" if ok else "red"))

    # ---------------- 会话 ----------------
    def _select_session(self):
        ctl = self.ctl
        if self.a.resume:
            idx = self._find_session(self.a.resume)
            if idx is None:
                print("找不到会话：%s（hagent 里输入 /sessions 查看）" % self.a.resume, file=sys.stderr)
                return False
            ctl.switchSession(idx)
            self._replay = True
        elif self.a.cont:
            items = ctl.sessionItems()
            latest = max(items, key=lambda s: s.get("updated") or 0) if items else None
            if latest and latest["idx"] != ctl._active:
                ctl.switchSession(latest["idx"])
            self._replay = True
        else:
            cur = ctl._sessions[ctl._active] if ctl._sessions else None
            if cur is None or cur.get("rows") or cur.get("history"):
                ctl.newSession()
            self._replay = False
        return True

    def _find_session(self, key):
        key = str(key).strip().lower()
        for i, s in enumerate(self.ctl._sessions):
            if s["id"].lower().startswith(key):
                return i
        return None

    def _apply_overrides(self):
        """命令行参数只管这一次运行：改完立刻把桌面版的默认值写回去。返回没能生效的参数说明。"""
        from PySide6.QtCore import QSettings
        s = QSettings("HoudiniAI", "Assistant")
        keys = ("last_provider", "last_model", "reasoning_effort")
        saved = {k: s.value(k) for k in keys}
        try:
            return self._apply_overrides_now()
        finally:
            for k, v in saved.items():
                if v is None:
                    s.remove(k)
                else:
                    s.setValue(k, v)

    def _apply_overrides_now(self):
        a, ctl = self.a, self.ctl
        bad = []
        if a.provider and a.provider != ctl._provider and not ctl.setProvider(a.provider):
            bad.append("没有这个供应商：%s（/provider 查看）" % a.provider)
            self.note(bad[-1], "red")
        if a.model and not ctl.runSlash("/model " + a.model).get("ok"):
            bad.append("没有这个模型：%s（/model 查看）" % a.model)
        if a.mode:
            ctl.setMode(a.mode)
        if a.effort and not ctl.runSlash("/effort " + a.effort).get("ok"):
            bad.append("当前模型不支持推理强度：%s（可选：%s）" % (a.effort, " / ".join(ctl._effort_levels())))
        for p in a.image:
            if not self._attach(p):
                bad.append("图片没有附上：%s" % p)
        return bad

    def _banner(self):
        if self.batch:
            return
        ctl = self.ctl
        s = ctl._sessions[ctl._active]
        from . import tui
        if not self.scripted and term._COLOR and tui.can_use():
            others = [x for i, x in enumerate(ctl._sessions) if i != ctl._active and (x.get("rows") or x.get("history"))]
            for ln in tui.welcome({
                    "version": app_version(), "greeting": "欢迎回来！" if others else "欢迎使用 Houdini Agent",
                    "model": ctl._model_name, "provider": ctl._get_provider_label(), "mode": ctl._mode,
                    "sid": s["id"], "cwd": os.getcwd(),
                    "session": s.get("title") if self._replay else ""}):
                self.out(ln)
        else:
            self.out(c("Houdini Agent", "accent", "bold") + c(" CLI %s" % app_version(), "gray"))
            self.out(c("  %s · %s · %s 模式 · 会话 %s" % (ctl._get_provider_label(), ctl._model_name, ctl._mode, s["id"]), "gray"))
            self.out(c("  /help 看命令 · Ctrl+C 停止回复 · 连按两次 Ctrl+C 或 /exit 退出", "gray"))
        if self._replay:
            self.renderer.reset(self.bridge._all_rows(), replay=True)
        else:
            self.renderer.reset(self.bridge._all_rows(), replay=False)
        if not self.scripted:
            threading.Thread(target=self._check_update, name="hagent-update-check", daemon=True).start()

    def _check_update(self):
        """交互模式启动时在后台查一次新版本（与桌面版同源，带 ETag 缓存），有就提示 hagent update。"""
        try:
            from houdini_agent.utils import updater
            r = updater.check_update(timeout=6.0)
        except Exception:
            return
        if r.get("has_update") and not r.get("error"):
            self._post(self.note, "有新版本 %s（当前 %s），运行 hagent update 更新" % (
                r["remote_version"], r["local_version"]), "accent")

    def _on_backend_ready(self):
        self.ready = True
        self._refresh_ctx(force=True)
        if self.batch and not self.sent:
            self._wait_houdini(self._batch_send)
        elif self.scripted and not self.go:
            self._wait_houdini(self._start_script)

    def _start_script(self):
        self.go = True
        self._pump()

    # ---------------- 事件 ----------------
    def on_event(self, kind, payload):
        if kind not in ("row", "rows"):
            return
        try:
            data = json.loads(payload)
        except ValueError:
            return
        if kind == "rows":
            self.renderer.reset(data, replay=False)
            return
        row = data.get("row") or {}
        if self.batch and self.a.output == "stream-json":
            self._emit_json({"type": "row", "row": row})
        self.renderer.running = bool(self.ctl._running)
        self.renderer.row(row)
        if self.tui is not None:
            self._refresh_ctx()
        if self.batch and row.get("type") == "ai":
            self.final_text = self._row_text(row)

    @staticmethod
    def _row_text(row):
        return "\n\n".join(str(b.get("md") or "") if b.get("kind") == "prose" and not b.get("notice")
                           else ("```%s\n%s\n```" % (b.get("lang") or "", b.get("code") or "")) if b.get("kind") == "code" else ""
                           for b in row.get("blocks") or [] if b.get("kind") in ("prose", "code")).strip()

    def _on_running_changed(self):
        running = bool(self.ctl._running)
        self.renderer.running = running
        if running:
            if not getattr(self, "_was_running", False):
                self._run_since = time.monotonic()
            self._was_running = True
            return
        # 切换会话等也会发 runningChanged：只有真跑过一轮才算「一轮结束」
        if not getattr(self, "_was_running", False):
            return
        self._was_running = False
        # runningChanged 在 _ui_done 一开头就发出，正文的最终解析和统计在它之后：等它做完再收尾
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._turn_finished)

    def _turn_finished(self):
        if self.ctl._running:
            return
        self._refresh_ctx(force=True)
        # 一轮结束：把最后几行按「已完成」再画一遍（收尾正文 / 结果行 / 统计）
        rows = self.bridge._all_rows()
        for r in rows[-3:]:
            if r:
                self.renderer.row(r)
        if self.batch:
            self._batch_turn_done(rows)
            return
        if not self.cur:
            self.show_prompt()

    # ---------------- 输入 ----------------
    def _on_input(self, text):
        if not self.scripted:
            self.on_line(text)
            return
        self.inbox.append(text)
        self._pump()

    def _on_eof(self):
        if not self.scripted:
            self.quit()
            return
        self.eof_seen = True
        self._pump()

    def _pump(self):
        """脚本模式：空闲（或正等回答）时取下一行；全部执行完且读到 EOF 就退出。"""
        if not self.scripted or not self.go:
            return
        while self.inbox and (self.cur is not None or not self.ctl._running):
            text = self.inbox.pop(0)
            if self.cur is None and text.strip():
                for ln in user_block(text):
                    self.out(ln)
            self.on_line(text)
            if self.ctl._running:
                return
        if self.eof_seen and not self.inbox and not self.ctl._running and self.cur is None:
            self.quit()

    def _line_from_thread(self, text):
        self._line_sig.emit(text)

    def _eof_from_thread(self):
        self._eof_sig.emit()

    def on_line(self, text):
        self.prompt_shown = False
        self.mid_line = False
        if self.cur is not None:
            if self.tui is not None:
                shown = "•" * min(len(text.strip()), 12) if self.tui.secret else text.strip()
                self.out(c("  ▸ ", "yellow") + c(shown or "（回车）", "gray"))
            self._answer(text)
            return
        t = text.strip()
        if self.tui is not None and t and self.is_command(t):
            self.out("")
            for ln in user_block(t):
                self.out(ln)
        if not t:
            if not self.ctl._running:
                self.show_prompt()
            return
        if self.is_command(t):
            self.command(t)
        else:
            self.send(t)
        if not self.ctl._running and self.cur is None:
            self.show_prompt()

    def send(self, text):
        ctl = self.ctl
        if ctl._session is None:
            self.note("AI 后端还在初始化，请稍等一两秒再发…", "yellow")
            return False
        if ctl._running:
            ok = ctl.send(text)
            if ok:
                if self.tui is not None:
                    for ln in user_block(text):
                        self.out(ln)
                self.note("↳ 已插入，模型下一步会读到（想等这轮结束再发，用 /queue）")
            return ok
        if self.tui is not None:
            return ctl.send(text)      # 输入框提交后自己擦掉，回显交给对话行
        self.renderer.skip_user.add(text)
        ok = ctl.send(text)
        if not ok:
            self.renderer.skip_user.discard(text)
        return ok

    def _on_sigint(self):
        now = time.monotonic()
        if getattr(self, "reader", None):
            self.reader.last_interrupt = now
        if self.cur is not None:
            self.out("")
            self._cancel_current()
            return
        if self.ctl._running:
            self.note("正在停止…（再按一次 Ctrl+C 强制退出）", "yellow")
            self.ctl.stop()
            if now - self.last_sigint < 1.5:
                self.quit()
            self.last_sigint = now
            return
        if self.batch or now - self.last_sigint < 2.0:
            self.quit()
            return
        self.last_sigint = now
        if self.tui is None:
            self.out("")
        self.note("再按一次 Ctrl+C 退出（或输入 /exit）")
        self.show_prompt()

    def quit(self):
        if self.ctl._running:
            self.ctl.stop()
        self.qt.quit()

    def _shutdown(self):
        try:
            # 没说过话的空会话不留在列表里
            ctl = self.ctl
            cur = ctl._sessions[ctl._active] if ctl._sessions else None
            if cur is not None and not self.model._items and not cur.get("history") and len(ctl._sessions) > 1:
                ctl.deleteSession(ctl._active)
            ctl._snapshot_active()
            ctl._save_all(flush=True)
        except Exception:
            pass
        if self._partial:
            self.out("")
        if not self.batch and self.tui is None:
            sys.stdout.write("\n")
            sys.stdout.flush()

    # ---------------- 交互（确认 / 提问 / 计划 / 选择） ----------------
    def on_interact(self, kind, data):
        if self.batch:
            self._batch_interact(kind, data)
            return
        if kind == "confirm" and self.auto_yes:
            self.note("自动同意：%s" % data.get("name"), "yellow")
            self.ctl.resolveConfirm(data["cid"], True)
            return
        self.ask(kind, data)

    def ask(self, kind, data):
        self.pending.append((kind, data))
        if self.cur is None:
            self._next_question()

    def _next_question(self):
        if self.tui is not None:
            self.tui.ask = None
            self.tui.secret = False
        if not self.pending:
            self.cur = None
            if not self.ctl._running:
                self.show_prompt()
            return
        self.cur = self.pending.pop(0)
        kind, d = self.cur
        if self.mid_line:
            self.out("")
        if kind == "confirm":
            self.out("")
            self.out("  " + c("╭ ", "yellow") + c("需要你确认  ", "yellow", "bold") + c(d.get("name") or "", "blue", "bold"))
            arg = str(d.get("arg") or "").strip()
            if arg:
                lines = arg[:3000].splitlines()
                name = d.get("name")
                lang = "python" if name == "execute_python" else "shell" if name == "execute_shell" else "text"
                for ln in lines[:16]:
                    self.out("  " + c("│ ", "yellow") + mdterm.highlight(ln.expandtabs(4), lang))
                if len(lines) > 16:
                    self.out("  " + c("│ ", "yellow") + c("… 还有 %d 行" % (len(lines) - 16), "gray"))
            self.out("  " + c("╰ ", "yellow") + c("y", "teal", "bold") + c(" 允许   ", "gray") + c("a", "blue", "bold")
                     + c(" 本会话都允许这个工具   ", "gray") + c("n", "rose", "bold") + c(" 拒绝", "gray"))
            self._ask_line("允许执行 %s 吗？(y / a / n)" % (d.get("name") or ""))
        elif kind == "askq":
            d["_i"] = 0
            d["_ans"] = {}
            self._ask_question_item(d)
        elif kind == "plan":
            self._ask_line("[回车] 确认执行   [e] 提修改意见   [n] 驳回")
        elif kind == "plan_edit":
            self._ask_line("说说要怎么改：")
        elif kind == "dialog":
            self.out(c("  ? " + str(d.get("title") or ""), "yellow", "bold"))
            if d.get("body"):
                self.out(term.indent(str(d["body"]), "    "))
            self._ask_line("[y] 确定   [n] 取消")
        elif kind == "apikey":
            self.out(c("  ? 填写 %s 的 API Key" % d.get("provider"), "yellow", "bold"))
            self._ask_line("粘贴后回车（输入后会从屏幕上擦掉；留空取消）：")
        elif kind == "pick":
            for n, it in enumerate(d["items"], 1):
                self.out("    %s %s" % (c("%d." % n, "gray"), it))
            self._ask_line(d.get("hint") or "输入编号（回车取消）：")

    def _ask_line(self, text):
        if self.tui is not None:
            self.tui.ask = text
            self.tui.secret = self.cur is not None and self.cur[0] == "apikey"
            self.tui.refresh()
            return
        sys.stdout.write("  " + c(text, "yellow") + " ")
        sys.stdout.flush()
        self.mid_line = True

    def _ask_question_item(self, d):
        qs = d.get("questions") or []
        q = qs[d["_i"]]
        self.out(c("  ? ", "yellow", "bold") + c(str(q.get("question") or q.get("prompt") or ""), "bold"))
        for n, o in enumerate(q.get("options") or [], 1):
            self.out("    %s %s" % (c("%d." % n, "gray"), o.get("label") or o.get("id")))
        multi = q.get("allow_multiple")
        self._ask_line("输入编号%s，或直接写你的回答：" % ("（多选用空格分开）" if multi else ""))

    def _answer(self, text):
        kind, d = self.cur
        t = text.strip()
        low = t.lower()
        ctl = self.ctl
        self.mid_line = False
        if kind == "confirm":
            if low in ("y", "yes", "是", "好", ""):
                ctl.resolveConfirm(d["cid"], True)
            elif low in ("a", "all", "always"):
                ctl.resolveConfirmSession(d["cid"], d.get("name") or "")
                ctl.resolveConfirm(d["cid"], True)
                self.note("本会话不再询问 %s" % d.get("name"))
            else:
                ctl.resolveConfirm(d["cid"], False)
        elif kind == "askq":
            qs = d.get("questions") or []
            q = qs[d["_i"]]
            key = q.get("id") or ("q%d" % d["_i"])
            opts = q.get("options") or []
            picks = []
            for tok in t.replace(",", " ").split():
                if tok.isdigit() and 1 <= int(tok) <= len(opts):
                    picks.append(opts[int(tok) - 1].get("id") or opts[int(tok) - 1].get("label"))
            if not t:
                self._ask_line("请回答（Ctrl+C 跳过整个提问）：")
                return
            if q.get("allow_multiple"):
                d["_ans"][key] = picks if picks and len(picks) == len(t.replace(",", " ").split()) else (picks or [t])
            else:
                d["_ans"][key] = picks[0] if len(picks) == 1 and t.isdigit() else t
            d["_i"] += 1
            if d["_i"] < len(qs):
                self._ask_question_item(d)
                return
            ctl.resolveQuestion(d["qid"], json.dumps(d["_ans"], ensure_ascii=False))
        elif kind == "plan":
            if low in ("", "y", "yes", "执行", "确认"):
                ctl.confirmPlan("")
            elif low in ("e", "edit", "改"):
                self.cur = ("plan_edit", d)
                self._next_question_keep()
                return
            elif low in ("n", "no", "驳回"):
                ctl.rejectPlan("")
                self.note("已驳回计划")
            else:
                ctl.revisePlan(t, json.dumps(d.get("payload") or {}, ensure_ascii=False))
        elif kind == "plan_edit":
            if t:
                ctl.revisePlan(t, json.dumps(d.get("payload") or {}, ensure_ascii=False))
        elif kind == "dialog":
            if low in ("y", "yes", "是", "确定"):
                ctl.acceptDialogConfirm(d["token"])
            else:
                ctl.cancelDialogConfirm(d["token"])
        elif kind == "apikey":
            if term._COLOR and self.tui is None:
                sys.stdout.write("\x1b[1A\x1b[2K")
                sys.stdout.flush()
            if t:
                ctl.submitApiKey(d["provider"], t)
        elif kind == "pick":
            if t.isdigit() and 1 <= int(t) <= len(d["items"]):
                d["on_pick"](int(t) - 1)
        self.cur = None
        self._next_question()

    def _next_question_keep(self):
        """当前问题换成了另一个（计划 → 修改意见）：直接问它。"""
        kind, d = self.cur
        self.pending.insert(0, (kind, d))
        self.cur = None
        self._next_question()

    def _cancel_current(self):
        kind, d = self.cur
        ctl = self.ctl
        if kind == "confirm":
            ctl.resolveConfirm(d["cid"], False)
        elif kind == "askq":
            ctl.resolveQuestion(d["qid"], json.dumps(d.get("_ans") or {}, ensure_ascii=False))
        elif kind == "dialog":
            ctl.cancelDialogConfirm(d["token"])
        self.note("已取消")
        self.cur = None
        self._next_question()

    # ---------------- 非交互（-p） ----------------
    def _wait_houdini(self, then):
        from PySide6.QtCore import QTimer
        wait = self.a.wait_houdini
        if wait is None:
            from houdini_agent.launcher.houdini_discovery import is_houdini_running
            wait = 15.0 if is_houdini_running() else 0.0
        deadline = time.monotonic() + max(0.0, wait)

        def check():
            if self.coord.connected or time.monotonic() >= deadline:
                then()
            else:
                QTimer.singleShot(250, check)
        check()

    def _batch_send(self):
        if self.sent:
            return
        self.sent = True
        text = (self.a.prompt or "").strip()
        if not text:
            print("消息是空的", file=sys.stderr)
            self.exit_code = 2
            self.qt.quit()
            return
        if self.is_command(text):
            r = self.ctl.runSlash(text)
            if r.get("send"):
                text = r["send"]
            else:
                self.qt.quit()
                return
        if self.a.output == "text":
            self.renderer.skip_user.add(text)
        if not self.ctl.send(text):
            self.exit_code = 1
            self.qt.quit()

    def _batch_interact(self, kind, d):
        ctl = self.ctl
        if kind == "confirm":
            ctl.resolveConfirm(d["cid"], self.auto_yes)
            if not self.auto_yes:
                self.note("非交互模式拒绝了 %s（加 --yes 自动同意）" % d.get("name"), "yellow")
        elif kind == "askq":
            ctl.resolveQuestion(d["qid"], json.dumps({"_": "非交互模式，用户无法回答：按你的判断选最稳妥的做法继续"},
                                                     ensure_ascii=False))
        elif kind == "plan":
            if self.auto_yes:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, lambda: ctl.confirmPlan(""))
                self._plan_pending = True

    def _batch_turn_done(self, rows):
        from PySide6.QtCore import QTimer
        if getattr(self, "_plan_pending", False):
            self._plan_pending = False
            return
        if self.ctl._queued_prompts:
            return
        last = next((r for r in reversed(rows) if r and r.get("type") == "ai"), None)
        if last:
            self.final_text = self._row_text(last)
            if any(b.get("notice") == "error" for b in last.get("blocks") or []):
                self.exit_code = 1
        QTimer.singleShot(0, self.qt.quit)

    def _batch_finish(self):
        if self.a.output == "json":
            s = self.ctl._sessions[self.ctl._active]
            self._emit_json({"result": self.final_text, "session_id": s["id"],
                             "is_error": bool(self.exit_code), "usage": dict(self.ctl._token_stats),
                             "model": self.ctl._model_name, "provider": self.ctl._provider})
        elif self.a.output == "stream-json":
            self._emit_json({"type": "result", "result": self.final_text, "is_error": bool(self.exit_code)})

    def _emit_json(self, obj):
        sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()

    # ---------------- 斜杠命令 ----------------
    _ALIAS = {"quit": "exit", "q": "exit", "new": "clear", "tokens": "context", "usage": "context",
              "cost": "context", "settings": "status", "config": "status", "branch": "fork", "bashes": "tasks",
              "retry": "regenerate", "img": "image"}

    def _cmd_fn(self, name):
        name = self._ALIAS.get(name, name)
        return getattr(self, "cmd_" + name.replace("-", "_"), None)

    def is_command(self, text):
        """/ 开头且第一个词是已知命令才算命令；/obj/geo1 这类 Houdini 路径照常当消息发出去。"""
        if not text.startswith("/") or len(text) < 2:
            return False
        name = text[1:].split(None, 1)[0].lower()
        return self._cmd_fn(name) is not None or bool(self.ctl.isSlashCommand(text))

    def command(self, text):
        name, _, arg = text[1:].partition(" ")
        name = name.strip().lower()
        arg = arg.strip()
        fn = self._cmd_fn(name)
        if fn is not None:
            fn(arg)
            return
        r = self.ctl.runSlash(text)
        if not r.get("ok"):
            self.note("没有这个命令：/%s（/help 查看）" % name, "red")
            return
        ui = r.get("ui") or ""
        if ui.startswith("mode:"):
            self.ctl.setMode(ui[5:])
            self.note("已切到 %s 模式" % ui[5:])
        if r.get("send"):
            self.send(r["send"])

    def cmd_help(self, arg):
        for k, v in help_rows():
            self.out(c("  " + k, "bold") if not v else "    %s  %s" % (c(term.ljust(k, 30), "accent"), v))

    def cmd_exit(self, arg):
        self.quit()

    def cmd_stop(self, arg):
        if self.ctl._running:
            self.ctl.stop()
            self.note("正在停止…")

    def cmd_clear(self, arg):
        if self.ctl._running:
            self.note("正在运行，先 /stop", "yellow")
            return
        self.ctl.newSession()
        self.note("新会话 %s" % self.ctl._sessions[self.ctl._active]["id"])

    def cmd_sessions(self, arg):
        if not self.ctl._running:
            self._reload_sessions()
        items = self.ctl.sessionItems()
        limit = None if arg == "all" else 20
        for n, s in enumerate(items[:limit], 1):
            mark = c("●", "accent") if s.get("active") else " "
            run = c(" 运行中", "yellow") if s.get("running") else ""
            self.out("  %s %s %s  %s %s%s" % (mark, c(str(n).rjust(2), "gray"), c(s["id"], "gray"),
                                             "  " * s.get("depth", 0) + clip(s["title"], 50), c(s.get("time", ""), "gray"), run))
        if limit and len(items) > limit:
            self.note("还有 %d 个，/sessions all 查看全部" % (len(items) - limit))
        return items

    def _reload_sessions(self):
        """另一个进程（桌面版）新建的会话：重读一次清单，当前会话保持不变。"""
        ctl = self.ctl
        sid = ctl._sessions[ctl._active]["id"]
        ctl._snapshot_active()
        ctl._save_all(flush=True)
        ctl.restore()
        idx = self._find_session(sid)
        if idx is not None and idx != ctl._active:
            ctl.switchSession(idx)

    def cmd_resume(self, arg):
        if self.ctl._running:
            self.note("正在运行，先 /stop", "yellow")
            return
        if not arg:
            self._reload_sessions()
            items = self.ctl.sessionItems()[:20]

            def pick(i):
                self._switch_to(items[i]["idx"])
            labels = ["%s  %s %s" % (clip(s["title"], 50), c(s["id"], "gray"), c(s.get("time", ""), "gray")) for s in items]
            self.ask("pick", {"items": labels, "on_pick": pick, "hint": "输入会话编号（回车取消）："})
            return
        items = self.ctl.sessionItems()
        if arg.isdigit() and 1 <= int(arg) <= len(items):
            self._switch_to(items[int(arg) - 1]["idx"])
            return
        idx = self._find_session(arg)
        if idx is None:
            self.note("找不到会话：" + arg, "red")
            return
        self._switch_to(idx)

    def _switch_to(self, idx):
        self.ctl.switchSession(idx)
        s = self.ctl._sessions[self.ctl._active]
        self.out("")
        self.out(c("── %s · %s ──" % (s["title"], s["id"]), "gray"))
        self.renderer.reset(self.bridge._all_rows(), replay=True)

    def cmd_delete(self, arg):
        items = self.ctl.sessionItems()
        if arg.isdigit() and 1 <= int(arg) <= len(items):
            it = items[int(arg) - 1]
        else:
            it = next((s for s in items if s.get("active")), None)
        if it is None:
            return
        self.ask("dialog", {"title": "删除会话「%s」？" % it["title"], "body": "会话记录会从磁盘删除，不能恢复。",
                            "token": self._local_confirm(lambda: self.ctl.deleteSession(it["idx"]))})

    def _local_confirm(self, fn):
        import uuid
        token = uuid.uuid4().hex[:10]
        self.ctl._confirm_actions[token] = fn
        return token

    def cmd_fork(self, arg):
        self.ctl.forkSession(-1)

    def cmd_rename(self, arg):
        if not arg:
            self.note("用法：/rename <名字>")
            return
        self.ctl.renameSession(self.ctl._active, arg)
        self.note("已重命名为 " + arg)

    def _user_rows(self):
        return [i for i, it in enumerate(self.model._items) if it.get("type") == "user"]

    def _ai_rows(self):
        return [i for i, it in enumerate(self.model._items) if it.get("type") == "ai"]

    def cmd_regenerate(self, arg):
        rows = self._ai_rows()
        if not rows:
            self.note("还没有回复")
            return
        self.ctl.regenerateFromRow(rows[-1])

    def cmd_continue(self, arg):
        self.ctl.continueResponse()

    def cmd_rewind(self, arg):
        rows = self._user_rows()
        n = int(arg) if arg.isdigit() else 1
        if not rows or n > len(rows):
            self.note("没有那么多条消息")
            return
        row = rows[-n]
        text = str((self.model._items[row].get("payload") or {}).get("text") or "")
        self.ask("dialog", {"title": "回到这条消息之前？", "body": clip(text, 200) + "\n\n之后的对话会删除，期间对场景的改动会一起撤回。",
                            "token": self._local_confirm(lambda: self._do_rewind(row))})

    def _do_rewind(self, row):
        self.ctl.rewindToRow(row, True)
        self.renderer.reset(self.bridge._all_rows(), replay=False)
        self.note("已回到之前的位置")

    def cmd_queue(self, arg):
        if not arg:
            for q in self.ctl.queuedPrompts():
                self.out("  · " + clip(q.get("text") or "", 80))
            return
        self.ctl.enqueuePrompt(arg)
        self.note("已排队，这轮结束后发送")

    def cmd_find(self, arg):
        if not arg:
            self.note("用法：/find <文字>")
            return
        low = arg.lower()
        hits = 0
        for r in self.bridge._all_rows():
            texts = [str((r.get("payload") or {}).get("text") or "")]
            texts += [str(b.get("md") or b.get("code") or "") for b in r.get("blocks") or []]
            for t in texts:
                for ln in t.splitlines():
                    if low in ln.lower():
                        hits += 1
                        who = "你" if r.get("type") == "user" else "Agent"
                        self.out("  %s %s" % (c(term.ljust(who, 5), "gray"), clip(ln.strip(), 120)))
        self.note("找到 %d 处" % hits)

    def cmd_copy(self, arg):
        self.ctl.runSlash("/copy " + arg)

    def cmd_export(self, arg):
        self.ctl.menuAction("export")

    # 模式与模型
    def cmd_mode(self, arg):
        m = {"agent": "Agent", "ask": "Ask", "plan": "Plan"}.get(arg.lower())
        if not m:
            self.note("当前 %s 模式；可选 agent / ask / plan" % self.ctl._mode)
            return
        self.ctl.setMode(m)
        self.note("已切到 %s 模式" % m)

    def cmd_provider(self, arg):
        ctl = self.ctl
        items = [p for p in ctl.providerItems() if not p.get("sep")]
        if not arg:
            for n, p in enumerate(items, 1):
                cur = c(" ●", "accent") if p.get("value") == ctl._provider else ""
                self.out("  %s %s %s%s" % (c(str(n).rjust(2), "gray"), str(p.get("value")).ljust(22), p.get("label") or "", cur))
            self.note("/provider <名字或编号> 切换")
            return
        hit = items[int(arg) - 1] if arg.isdigit() and 1 <= int(arg) <= len(items) else \
            next((p for p in items if str(p.get("value")).lower() == arg.lower() or str(p.get("label")).lower() == arg.lower()), None)
        if hit is None or not ctl.setProvider(hit.get("value")):
            self.note("没有这个供应商：" + arg, "red")
            return
        self.note("已切到 %s · %s" % (ctl._get_provider_label(), ctl._model_name))
        if ctl._sub_kind() and not ctl._sub_logged_in():
            self.note("这个订阅还没登录：/login", "yellow")

    def cmd_model(self, arg):
        ctl = self.ctl
        items = ctl.modelItems()
        if not arg:
            for n, m in enumerate(items, 1):
                cur = c(" ●", "accent") if m.get("value") == ctl._model_name else ""
                self.out("  %s %s%s" % (c(str(n).rjust(2), "gray"), m.get("label") or m.get("value"), cur))
            self.note("/model <名字或编号> 切换")
            return
        if arg.isdigit() and 1 <= int(arg) <= len(items):
            arg = str(items[int(arg) - 1].get("value"))
        ctl.runSlash("/model " + arg)

    def cmd_effort(self, arg):
        self.ctl.runSlash("/effort " + arg)

    def cmd_login(self, arg):
        ctl = self.ctl
        kinds = {"codex": "codex", "chatgpt": "codex", "claude": "claude_sub", "antigravity": "antigravity",
                 "google": "antigravity"}
        target = kinds.get(arg.lower()) if arg else (ctl._provider if ctl._sub_kind() else "codex")
        if not target:
            self.note("可选：codex（ChatGPT）/ claude / antigravity", "red")
            return
        ctl._sub_dialog_provider = target
        st = ctl.subscriptionStatus()
        if any(not a.get("expired") for a in st.get("accounts") or []):
            self.note("已登录：" + ", ".join(a.get("email") or "?" for a in st["accounts"]), "green")
            return
        ctl.subscriptionDialogOpened()
        self._sub_msg = ""
        ctl.subscriptionLogin(target == "codex")

    def _on_sub_changed(self):
        st = self.ctl.subscriptionStatus()
        msg = st.get("message") or ""
        url = st.get("deviceUrl") or st.get("loginUrl") or ""
        code = st.get("deviceCode") or ""
        key = (msg, url, code)
        if key == self._sub_msg:
            return
        self._sub_msg = key
        if msg:
            self.note(msg, "cyan")
        if url:
            self.note("登录地址：" + url, "cyan")
        if code:
            self.note("验证码：" + code, "bold")

    def cmd_logout(self, arg):
        self.ctl._confirm_sub_logout()

    def cmd_key(self, arg):
        parts = arg.split(None, 1)
        provider = parts[0] if parts else self.ctl._provider
        if len(parts) == 2:
            self.ctl.submitApiKey(provider, parts[1])
            return
        self.ask("apikey", {"provider": provider})

    # 场景
    def cmd_houdini(self, arg):
        ctl = self.ctl
        sub, _, rest = arg.partition(" ")
        insts = list(ctl._houdini_instances or [])
        if sub in ("", "list"):
            if not insts:
                self.note("没有已连接的 Houdini。/houdini launch 启动一个；已经开着的话等几秒会自动连上")
                return
            for n, i in enumerate(insts, 1):
                mark = c("●", "accent") if i.get("active") else " "
                self.out("  %s %s %s %s" % (mark, c(str(n).rjust(2), "gray"), i.get("label") or ":%s" % i.get("port"),
                                            c(":%s · PID %s" % (i.get("port"), i.get("pid")), "gray")))
            return
        if sub == "use":
            if rest.isdigit() and 1 <= int(rest) <= len(insts):
                ctl.selectHoudiniInstance(str(insts[int(rest) - 1].get("port")))
            else:
                self.note("用法：/houdini use <编号>")
            return
        if sub == "refresh":
            ctl.selectHoudiniInstance("__refresh__")
            return
        if sub == "launch":
            from houdini_agent.launcher.houdini_discovery import find_houdini_installs
            installs = self.coord.installs or find_houdini_installs()
            self.coord.installs = installs
            if not installs:
                self.note("这台电脑上没找到 Houdini 安装", "red")
                return

            def launch(i):
                self._picked = installs[i]
                self.coord.launch_another()
            labels = ["Houdini %s  %s" % (x.get("version", ""), c(x.get("path") or x.get("exe") or "", "gray")) for x in installs]
            if rest.isdigit() and 1 <= int(rest) <= len(installs):
                launch(int(rest) - 1)
            elif len(installs) == 1:
                launch(0)
            else:
                self.ask("pick", {"items": labels, "on_pick": launch, "hint": "启动哪个版本？输入编号："})
            return
        self.note("用法：/houdini [list|use <编号>|launch [编号]|refresh]")

    def _pick_install(self, installs):
        sel, self._picked = self._picked, None
        return sel

    def _hint_open_houdini(self):
        self.note("需要连接 Houdini：/houdini launch 启动，或打开已安装 Houdini Agent 集成包的 Houdini", "yellow")

    def cmd_keep(self, arg):
        if arg in ("", "all"):
            self.ctl.keepAll()
            self.note("已保留全部节点改动")
        elif self.ctl.keepNodeOp(arg.lstrip("#")):
            self.note("已保留 #" + arg.lstrip("#"))

    def cmd_undo(self, arg):
        if arg in ("", "all"):
            self.ctl.undoAll()
        elif self.ctl.undoNodeOp(arg.lstrip("#")):
            self.note("已撤销 #" + arg.lstrip("#"))

    def _attach(self, path):
        """附一张图，返回是否附上。"""
        p = Path(path.strip().strip('"')).expanduser()
        if not p.is_file():
            self.note("找不到图片：%s" % p, "red")
            return False
        before = len(self.ctl._pending_images)
        self.ctl.attachImage(p.resolve().as_uri())
        added = len(self.ctl._pending_images) > before
        if added:
            self.note("已附图：%s（随下一条消息发送）" % p.name)
        return added

    def cmd_image(self, arg):
        if not arg:
            self.note("用法：/image <图片路径>")
            return
        self._attach(arg)

    def cmd_images(self, arg):
        if arg == "clear":
            self.ctl.clearImages()
            self.note("已清空附图")
        else:
            self.note("已附 %d 张图；/images clear 清空" % len(self.ctl._pending_images))

    def cmd_paste(self, arg):
        before = len(self.ctl._pending_images)
        self.ctl.pasteImage()
        if len(self.ctl._pending_images) > before:
            self.note("已附剪贴板图片")

    # 工具与资料
    def cmd_skills(self, arg):
        rows = self.ctl._slash_table()
        skills = [r for r in rows if r["kind"] == "skill"]
        for r in skills:
            self.out("  %s %s" % (c(term.ljust(r["cmd"], 26), "accent"), r["desc"]))
        self.note("共 %d 个；/<skill名> [要求] 按它来做" % len(skills))

    def cmd_memory(self, arg):
        if arg in ("on", "off"):
            self.ctl.setMemoryEnabled(arg == "on")
            self.note("长期记忆 " + arg.upper())
            return
        st = self.ctl.memoryStats() or {}
        self.out(c("  长期记忆 %s" % ("ON" if self.ctl._memory_enabled else "OFF"), "bold"))
        for k, v in st.items():
            if isinstance(v, (int, float, str)) and v != "":
                self.out("    %s: %s" % (k, v))
        for kind in ("project", "global"):
            try:
                items = self.ctl.memoryItems(kind) or []
            except Exception:
                items = []
            for it in items[:30]:
                self.out("    %s %s" % (c(kind[:4], "gray"), clip(it.get("title") or it.get("name") or it.get("text") or "", 100)))

    def cmd_permissions(self, arg):
        self.ctl.runSlash("/permissions " + arg)
        self.note("执行前确认 " + ("ON" if self.ctl._confirm_mode else "OFF"))

    def cmd_yes(self, arg):
        self.auto_yes = arg != "off" if arg else not self.auto_yes
        self.note("自动同意确认 " + ("ON（本次运行）" if self.auto_yes else "OFF"))

    def cmd_tasks(self, arg):
        st = self.ctl.inspectorState() or {}
        jobs = st.get("bgJobs") or st.get("tasks") or []
        if not jobs:
            self.note("没有后台任务")
        for j in jobs:
            self.out("  %s %s %s" % (c(str(j.get("id") or "")[:8], "gray"), clip(j.get("title") or j.get("label") or j.get("command") or "", 70),
                                     c(str(j.get("status") or j.get("state") or ""), "gray")))

    def cmd_library(self, arg):
        if arg == "sync":
            self.ctl.refreshLibrary()
            self.note("正在同步 Meshy 资产库…")
            return
        items = self.ctl.libraryItems() or []
        if not items:
            self.note("资产库是空的（/library sync 同步；需要先 /key meshy）")
        for it in items[:40]:
            self.out("  %s %s %s" % (c(str(it.get("id") or "")[:10], "gray"), clip(it.get("prompt") or it.get("name") or "", 70),
                                     c(str(it.get("kind") or it.get("type") or ""), "gray")))

    def cmd_meshy(self, arg):
        acc = self.ctl.meshyAccount() or {}
        if not acc.get("connected"):
            self.note("还没连接 Meshy：/key meshy")
            return
        self.out("  Meshy  %s  余额 %s" % (acc.get("key") or acc.get("masked") or "", acc.get("balance")))

    def cmd_watch(self, arg):
        items = self.ctl.watchItems() or []
        if not items:
            self.note("没有定时任务（让 Agent 帮你建：例如「每 30 分钟检查一次报错」）")
        for it in items:
            self.out("  %s %s 每 %s 分钟 %s" % (c(str(it.get("id"))[:8], "gray"), it.get("name"), it.get("interval_min") or it.get("interval"),
                                             "" if it.get("enabled", True) else c("已暂停", "gray")))

    def cmd_context(self, arg=""):
        st = self.ctl.tokenStats() or {}
        used, limit = int(st.get("ctx_used") or 0), int(st.get("ctx_limit") or 0)
        pct = float(st.get("ctx_pct") or 0.0)
        self.out("  " + c("上下文  ", "accent", "bold") + c("%s / %s" % (_k(used), _k(limit)), "bold")
                 + c("  %d%%  ·  距自动压缩还有 %s" % (round(pct * 100), _k(st.get("until_compact"))), "gray"))
        parts = [("对话", "bd_messages", "#7AA2F7"), ("系统提示", "bd_system", "#BB9AF7"),
                 ("内置工具", "bd_systools", "#7DCFFF"), ("MCP 工具", "bd_mcp", "#2DD4BF"),
                 ("插件工具", "bd_plugin", "#73DACA"), ("技能", "bd_skills", "#E0AF68"), ("记忆", "bd_memory", "#FF9E64")]
        if st.get("has_breakdown") and limit:
            W = max(20, min(term.width() - 8, 72))
            seg, acc = "", 0
            for _, key, col in parts:
                n = int(round(int(st.get(key) or 0) / limit * W))
                seg += c("█" * n, col)
                acc += n
            self.out("  " + seg + c("░" * max(0, W - acc), "faint"))
            for label, key, col in parts:
                v = int(st.get(key) or 0)
                if v:
                    self.out("  %s %s %s" % (c("■", col), c(term.ljust(label, 10), "gray"), _k(v)))
        self.out("")
        self.out("  " + c("用量  ", "accent", "bold") + c("%d 次请求 · 输入 %s · 输出 %s · 缓存命中 %d%%" % (
            int(st.get("requests") or 0), _k(st.get("input")), _k(st.get("output")),
            round(float(st.get("cache_hit_rate") or 0) * 100)), "gray"))

    def cmd_diff(self, arg):
        try:
            n = max(1, int(arg or 1))
        except ValueError:
            n = 1
        self.renderer.show_diffs(n)

    def cmd_compact(self, arg):
        self.ctl.menuAction("optimize")

    def cmd_status(self, arg):
        ctl = self.ctl
        st = {}
        try:
            st = ctl.inspectorState() or {}
        except Exception:
            pass
        s = ctl._sessions[ctl._active]
        lines = [
            ("版本", app_version()),
            ("模型", "%s · %s" % (ctl._get_provider_label(), ctl._model_name)),
            ("推理强度", ctl._current_effort()),
            ("模式", ctl._mode),
            ("Houdini", st.get("instanceLabel") if st.get("houdiniConnected") else "未连接"),
            ("场景", st.get("hipPath") or "—"),
            ("上下文", st.get("ctxText") or ctl._ctx_text),
            ("执行前确认", "ON" if ctl._confirm_mode else "OFF"),
            ("自动同意", "ON" if self.auto_yes else "OFF"),
            ("长期记忆", "ON" if ctl._memory_enabled else "OFF"),
            ("会话", "%s · %s" % (s["title"], s["id"])),
            ("会话目录", str(ctl._cache_dir or "")),
        ]
        for k, v in lines:
            self.out("  %s %s" % (c(term.ljust(k, 9), "gray"), v))

    def cmd_release_notes(self, arg):
        from houdini_agent.utils import release_notes
        ver = arg or app_version()
        rel = next((r for r in release_notes.load("zh") if r["version"] == ver), None)
        if rel is None:
            self.note("没有 %s 的更新日志" % ver, "red")
            return
        self.out(c("  v%s · %s" % (rel["version"], rel["date"]), "accent", "bold"))
        for key, label in (("added", "新增"), ("improved", "改进"), ("fixed", "修复")):
            if rel[key]:
                self.out(c("  " + label, "bold"))
                for x in rel[key]:
                    self.out("    · " + x)
        self.note("完整历史：https://houdini-agent.com/help/release-notes/")

    def cmd_lang(self, arg):
        if arg in ("zh", "en"):
            self.ctl.menuAction("lang_" + arg)
            self._cmd_cache = None

    def cmd_verbose(self, arg):
        self.verbose = self.renderer.verbose = not self.renderer.verbose
        self.note("细节 " + ("显示" if self.verbose else "隐藏"))

    def cmd_update(self, arg):
        """和 hagent update 一样按安装方式更新；增量补丁只暂存，下次启动时换上（不在运行中换代码）。"""
        try:
            from houdini_agent.cli import update
            update.run(out=self.note, apply_now=False)
        except Exception as e:
            self.note("更新失败：%s" % e, "red")

    def cmd_feedback(self, arg):
        if not arg:
            self.note("用法：/feedback <内容>")
            return
        self.ctl.sendFeedback(arg, False)

    def _info(self, title, body):
        self.out(c("  " + str(title), "bold"))
        self.out(term.indent(str(body), "    "))
