# -*- coding: utf-8 -*-
"""hagent mcp：把 Houdini Agent 的全部工具和 Skill 作为 MCP 服务器（stdio）提供给 Claude Code、Codex 等 Agent。

    claude mcp add --scope user hagent -- hagent mcp
    codex mcp add hagent -- hagent mcp

协议是一行一条 JSON-RPC。标准输出只能有协议内容：启动时把它单独留下，进程里其它输出（包括子进程的）都转到标准错误。
"""

import json
import os
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
NAME_MAX = 50               # 客户端会加上 mcp__<服务器名>__ 前缀，整个名字不能超过 64
# 外部 Agent 自己就有的能力：不占它的工具列表（hagent tool 仍然能调）
_HOST_HAS = frozenset({"read_file", "read_image", "list_directory", "write_file", "edit_file", "glob_files",
                       "grep_files", "web_search", "fetch_webpage"})
INSTRUCTIONS = """\
Houdini Agent: work inside running Houdini, Unreal Engine, Unity and Blender, and generate 3D assets with Meshy.
- Before a task, call list_skills and read the matching skill with run_skill; skills hold tested workflows and node names.
- Tools prefixed ue_, unity_ and blender_ act on those apps; the other scene tools act on Houdini. Start with \
list_houdini_instances, ue_status, unity_status or blender_status to see what is connected.
- Build in small steps, then check errors and look at the result (capture_viewport and similar tools return images).
- Meshy generation tools spend the user's credits. Say so before using them.
- list_checkpoints and restore_checkpoint bring back an earlier version of the Houdini scene.
- Long work can run in the background (see each tool's background parameter); its result is attached to a later tool result, or use \
get_background_job.
- If a skill mentions a tool you do not have (such as read_file or web_search), use your own equivalent."""


class Server:
    def __init__(self, host, write, apps=()):
        self.host = host
        self.apps = set(apps)
        self._write = write
        self._wlock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="hagent-mcp")
        self._running = {}          # 请求 id -> True；取消时知道是不是只剩它在跑
        self._listed = None

    # ---- 输出 ----
    def send(self, msg):
        with self._wlock:
            self._write(json.dumps(dict({"jsonrpc": "2.0"}, **msg), ensure_ascii=False, default=str))

    # ---- 工具清单 ----
    def tools(self):
        from . import headless
        rows = [(app, fn) for app, fn in headless.catalog()
                if fn["name"] not in _HOST_HAS and (not self.apps or app in self.apps or app == "general")]
        rows += [("general", t["function"]) for t in self.external()]
        out = []
        for _app, fn in rows:
            if len(fn["name"]) > NAME_MAX:
                print("[mcp] 工具名太长，没有提供：%s" % fn["name"], file=sys.stderr)
                continue
            out.append({"name": fn["name"], "description": fn.get("description") or "",
                        "inputSchema": fn.get("parameters") or {"type": "object", "properties": {}},
                        "annotations": {"readOnlyHint": headless.is_readonly(fn["name"])}})
        return out

    def external(self):
        """用户在 Houdini Agent 里装的连接器的工具（后台连上后才有）。"""
        deferred = getattr(self.host.session, "deferred_tools", None) or {}
        return [t for n, t in deferred.items() if n.startswith("mcp__")]

    def check_changed(self):
        """连接器连上 / 开关之后，工具清单变了就通知客户端重新取。"""
        if self._listed is None:
            return
        now = sorted(t["function"]["name"] for t in self.external())
        if now != self._listed:
            self._listed = now
            self.send({"method": "notifications/tools/list_changed"})

    # ---- 请求 ----
    def handle(self, msg):
        """在读取线程里调用；工具调用转到线程池，其余当场回答。"""
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if method == "notifications/cancelled":
            if set(self._running) == {params.get("requestId")}:
                self.host.stop()
            return
        if rid is None or method is None:
            return
        if method == "tools/call":
            self._running[rid] = True
            self._pool.submit(self._call, rid, params)
            return
        try:
            result = self._answer(method, params)
        except Exception as e:
            traceback.print_exc()
            self.send({"id": rid, "error": {"code": -32603, "message": str(e)}})
            return
        if result is None:
            self.send({"id": rid, "error": {"code": -32601, "message": "Method not found: %s" % method}})
        else:
            self.send({"id": rid, "result": result})

    def _answer(self, method, params):
        if method == "initialize":
            from .app import app_version
            want = params.get("protocolVersion")
            return {"protocolVersion": want if want in VERSIONS else VERSIONS[0],
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": "hagent", "title": "Houdini Agent", "version": app_version()},
                    "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if method == "tools/list":
            tools = self.tools()
            self._listed = sorted(t["function"]["name"] for t in self.external())
            return {"tools": tools}
        return None

    def _call(self, rid, params):
        try:
            result = self.result(self.host.call(str(params.get("name") or ""), params.get("arguments") or {}))
        except Exception as e:
            traceback.print_exc()
            result = {"content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}], "isError": True}
        finally:
            self._running.pop(rid, None)
        self.send({"id": rid, "result": result})

    def result(self, res):
        from . import headless
        clean, images = headless.split_images(res)
        ok = bool(clean.pop("success", True))
        clean = {k: v for k, v in clean.items() if v not in ("", None)}
        key = "result" if ok else "error"
        text = clean[key] if set(clean) == {key} and isinstance(clean[key], str) \
            else json.dumps(clean, ensure_ascii=False, indent=1, default=str)
        content = [{"type": "text", "text": text}]
        content += [{"type": "image", "data": b64, "mimeType": mt} for b64, mt in images]
        content += [{"type": "text", "text": n} for n in self.host.ctl.take_notes()]
        return {"content": content, "isError": not ok}


def _own_stdio():
    """把标准输入输出留给协议：别处的 print 和子进程继承到的是标准错误 / 空输入。"""
    rfd, wfd = os.dup(0), os.dup(1)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return os.fdopen(rfd, "rb"), os.fdopen(wfd, "wb")


def run(apps=()):
    reader, writer = _own_stdio()
    # 连接器里又配了 hagent mcp 时，里层的不再连接器，避免一层套一层地启动
    nested = os.environ.get("HAGENT_MCP") == "1"
    os.environ["HAGENT_MCP"] = "1"
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer

    from . import headless

    def write(line):
        writer.write(line.encode("utf-8") + b"\n")
        writer.flush()

    host = headless.Host(persistent=True, connectors=not nested)
    server = Server(host, write, apps)

    def read():
        try:
            for raw in reader:
                if not raw.strip():
                    continue
                try:
                    msg = json.loads(raw.decode("utf-8"))
                except ValueError as e:
                    server.send({"id": None, "error": {"code": -32700, "message": "Parse error: %s" % e}})
                    continue
                for m in msg if isinstance(msg, list) else [msg]:
                    server.handle(m)
        except OSError:
            pass
        finally:                    # 客户端关掉了管道：收尾退出
            host.stop()
            host.close()
            os._exit(0)

    threading.Thread(target=read, name="hagent-mcp-read", daemon=True).start()
    timer = QTimer()
    timer.setInterval(2000)
    timer.timeout.connect(server.check_changed)
    timer.start()
    return host.qt.exec()
