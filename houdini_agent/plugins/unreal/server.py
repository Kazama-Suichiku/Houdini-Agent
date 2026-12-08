# -*- coding: utf-8 -*-
"""UE 侧 Bridge 服务（在编辑器的 Python 里运行，只依赖标准库 + unreal）。

协议与 Houdini Bridge 相同：每行一个 JSON 请求 {"id","action","payload"}，回一行
{"success", "result" | "error", "busy"?}。

- ping / stop 在 socket 线程直接回答：游戏线程被卡住（编译着色器、导入、弹窗）时照样秒回，
  并报告游戏线程多久没转（main_lag）和正在执行的工具
- execute_tool 排进队列，由 Slate tick 回调在游戏线程执行；同一时间只执行一个，
  忙时直接回 busy，绝不排队后再执行（避免客户端超时后重复写）
- 每个编辑器实例登记到 %LOCALAPPDATA%/HoudiniAgent/ue_bridges/<pid>.json
"""

from __future__ import annotations

import atexit
import base64
import json
import os
import socket
import socketserver
import threading
import time
import traceback
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root

BRIDGE_REV = 3        # 2 = ue_capture_viewport 支持 camera / frame；3 = 场景面板（panel_inspect / panel_set）
HOST = "127.0.0.1"
BASE_PORT = 45300
PORT_SPAN = 20

_STOP = threading.Event()             # 「停止」：ue_execute_python 每行 Python 前检查
_INFLIGHT = threading.Semaphore(1)
_RUNNING = {}                         # {"name", "since"}
_JOBS = []                            # 待在游戏线程执行的任务
_JOBS_LOCK = threading.Lock()
_TICK = {"t": None}
_STATE = {"server": None, "port": None, "reg": None, "tick_handle": None, "meta": {}}


def _base_dir() -> Path:
    """登记 / 日志目录；HAGENT_STATE_DIR 可覆盖（测试用，避免改 LOCALAPPDATA——UE 自己的缓存也在那）。"""
    d = os.environ.get("HAGENT_STATE_DIR")
    return Path(d) if d else data_root()


def _log(msg):
    try:
        p = _base_dir() / "ue_bridge.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg).rstrip() + "\n")
    except Exception:
        pass


def _json_default(o):
    return str(o)


# ─────────────────────────── 游戏线程 ───────────────────────────

class _Job:
    def __init__(self, fn):
        self.fn = fn
        self.done = threading.Event()
        self.result = None


def _on_tick(_delta=0.0):
    """Slate tick（游戏线程）：记心跳，执行一个排队的任务。"""
    _TICK["t"] = time.time()
    with _JOBS_LOCK:
        job = _JOBS.pop(0) if _JOBS else None
    if job is None:
        return
    try:
        job.result = job.fn()
    except Exception as exc:
        job.result = {"success": False, "error": "%s: %s" % (type(exc).__name__, exc),
                      "traceback": traceback.format_exc()[-1500:]}
    finally:
        _TICK["t"] = time.time()
        job.done.set()


def _run_on_game_thread(fn, timeout):
    job = _Job(fn)
    with _JOBS_LOCK:
        _JOBS.append(job)
    if not job.done.wait(timeout):
        return None, job
    return job.result, job


# ─────────────────────────── 请求处理 ───────────────────────────

def _ping():
    now = time.time()
    t = _TICK.get("t")
    info = dict(_STATE["meta"])
    info.update({"status": "ok", "app": "unreal", "pid": os.getpid(), "port": _STATE["port"],
                 "bridge_rev": BRIDGE_REV, "main_lag": round(now - t, 1) if t else None})
    cur = dict(_RUNNING)
    if cur.get("name"):
        info["running_tool"] = cur["name"]
        info["running_for"] = round(now - cur.get("since", now), 1)
    return info


def _stop():
    _STOP.set()
    return {"running_tool": _RUNNING.get("name") or ""}


def _await_file(res, timeout):
    """截图类工具：游戏线程只发起，文件在之后几帧写出——在 socket 线程等文件写完再读。"""
    path = res.pop("_await_file", "")
    deadline = time.time() + float(timeout or 20)
    last = -1
    while time.time() < deadline:
        if os.path.isfile(path):
            size = os.path.getsize(path)
            if size > 0 and size == last:
                with open(path, "rb") as f:
                    data = f.read()
                res["_viewport_image"] = base64.b64encode(data).decode("ascii")
                res["_image_media_type"] = "image/png"
                return res
            last = size
        time.sleep(0.25)
    return {"success": False, "error": "截图没有在 %.0f 秒内写出（编辑器窗口最小化或在后台时可能不渲染）" % float(timeout or 20)}


_HOT_MODULES = ("houdini_agent.plugins.unreal.api_index", "houdini_agent.plugins.unreal.ue_material",
                "houdini_agent.plugins.unreal.ue_code", "houdini_agent.plugins.unreal.ue_blueprint",
                "houdini_agent.plugins.unreal.ue_widget",
                "houdini_agent.plugins.unreal.ue_tools")
_HOT_MTIME = {}


def _reload_changed():
    """UE 端的工具代码在磁盘上变了（Agent 更新、改代码）就重新载入：UE 常开不关，
    否则一直跑启动时载入的旧代码，只重启 Agent 不生效。在游戏线程、工具执行前调用。"""
    import importlib
    import sys
    changed = False
    for name in _HOT_MODULES:
        mod = sys.modules.get(name)
        path = getattr(mod, "__file__", None)
        if not path:
            continue
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        seen = _HOT_MTIME.setdefault(name, mtime)
        # ue_tools 排最后：它的 TOOLS 表合并了各子模块的函数对象，子模块重载后要跟着重载才会指向新函数
        if mtime != seen or (changed and name.endswith(".ue_tools")):
            changed = True
            try:
                importlib.reload(mod)
                _HOT_MTIME[name] = mtime
                _log("reloaded %s (changed on disk)" % name)
            except Exception as exc:        # 新代码有错：留着旧模块继续用
                _log("reload of %s failed: %r" % (name, exc))


def _execute_tool(payload):
    name = str((payload or {}).get("name") or "")
    args = (payload or {}).get("args") or {}
    if not name:
        return {"success": False, "error": "missing tool name"}
    if not _INFLIGHT.acquire(blocking=False):
        cur = dict(_RUNNING)
        return {"success": False, "busy": True,
                "error": "UE 正忙：上一个工具（%s，已 %.0f 秒）还没在游戏线程完成。等它完成后再继续。"
                         % (cur.get("name", "?"), time.time() - cur.get("since", time.time()))}
    _RUNNING.update({"name": name, "since": time.time()})
    _STOP.clear()
    released = [False]

    def run():
        from houdini_agent.plugins.unreal import ue_tools
        _reload_changed()
        return ue_tools.dispatch(name, args, _STOP)

    try:
        wait = max(10.0, float(args.get("timeout") or 60) + 15.0) if name == "execute_python" else 120.0
        res, job = _run_on_game_thread(run, wait)
        if res is None:
            # 还在游戏线程里跑：互斥要等它真正结束才放开
            def _release_later():
                job.done.wait()
                _RUNNING.clear()
                _INFLIGHT.release()
            released[0] = True
            threading.Thread(target=_release_later, daemon=True).start()
            return {"success": False, "busy": True,
                    "error": "UE 在 %.0f 秒内没有完成 %s（游戏线程可能在编译着色器、导入资产或有弹窗）。"
                             "调用可能仍在执行，先用只读工具确认结果，不要重复发起。" % (wait, name)}
        if isinstance(res, dict) and res.get("_await_file"):
            res = _await_file(res, args.get("timeout") or 20)
        return res if isinstance(res, dict) else {"success": False, "error": "tool returned non-dict"}
    finally:
        if not released[0]:
            _RUNNING.clear()
            _INFLIGHT.release()


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(64 * 1024 * 1024)
        if not line:
            return
        try:
            req = json.loads(line.decode("utf-8", "replace"))
            action = req.get("action")
            payload = req.get("payload") or {}
            if action == "ping":
                result = _ping()
            elif action == "stop":
                result = _stop()
            elif action == "execute_tool":
                result = _execute_tool(payload)
                if isinstance(result, dict) and result.get("busy"):
                    out = {"id": req.get("id"), "success": False, "busy": True, "error": result.get("error")}
                    self.wfile.write((json.dumps(out, ensure_ascii=False) + "\n").encode("utf-8"))
                    return
            else:
                raise RuntimeError("unknown action: %s" % action)
            out = {"id": req.get("id"), "success": True, "result": result}
        except Exception as exc:
            out = {"success": False, "error": str(exc), "traceback": traceback.format_exc()}
        self.wfile.write((json.dumps(out, ensure_ascii=False, default=_json_default) + "\n").encode("utf-8"))


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = (os.name != "nt")
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# ─────────────────────────── 启动 / 登记 ───────────────────────────

def _collect_meta():
    meta = {}
    try:
        import unreal
        meta["engine"] = unreal.SystemLibrary.get_engine_version()
        meta["project"] = unreal.Paths.convert_relative_path_to_full(unreal.Paths.get_project_file_path() or "")
        meta["project_name"] = unreal.SystemLibrary.get_game_name() or ""
        lib = getattr(unreal, "HoudiniAgentLandscapeLibrary", None)      # C++ 辅助插件（launch 时用 -PLUGIN= 带上）
        meta["helper_plugin"] = lib.get_version() if lib is not None else ""
    except Exception:
        pass
    return meta


def _register(port):
    d = _base_dir() / "ue_bridges"
    d.mkdir(parents=True, exist_ok=True)
    p = d / ("%d.json" % os.getpid())
    data = dict(_STATE["meta"], pid=os.getpid(), port=port, started_at=time.time())
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _STATE["reg"] = p


def shutdown():
    srv = _STATE.get("server")
    if srv is not None:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
        _STATE["server"] = None
    reg = _STATE.get("reg")
    if reg is not None:
        try:
            reg.unlink()
        except OSError:
            pass
        _STATE["reg"] = None
    h = _STATE.get("tick_handle")
    if h is not None:
        try:
            import unreal
            unreal.unregister_slate_post_tick_callback(h)
        except Exception:
            pass
        _STATE["tick_handle"] = None


def start(tick=True):
    """启动服务（重复调用无副作用）。tick=False 供测试：由调用方手动驱动 _on_tick。"""
    if _STATE.get("server") is not None:
        return _STATE["port"]
    _STATE["meta"] = _collect_meta()
    base = int(os.environ.get("HAGENT_UE_BRIDGE_PORT") or BASE_PORT)
    srv = None
    for port in range(base, base + PORT_SPAN):
        try:
            srv = _Server((HOST, port), _Handler)
            break
        except OSError:
            continue
    if srv is None:
        raise RuntimeError("ports %d-%d are all in use" % (base, base + PORT_SPAN - 1))
    _STATE["server"], _STATE["port"] = srv, srv.server_address[1]
    threading.Thread(target=srv.serve_forever, name="HoudiniAgentUEBridge", daemon=True).start()
    if tick:
        import unreal
        _STATE["tick_handle"] = unreal.register_slate_post_tick_callback(_on_tick)
        try:
            unreal.register_python_shutdown_callback(shutdown)
        except Exception:
            pass
    atexit.register(shutdown)
    _register(_STATE["port"])
    _TICK["t"] = time.time()
    _log("UE bridge listening on %s:%s (%s)" % (HOST, _STATE["port"], _STATE["meta"]))
    try:
        import unreal
        unreal.log("[Houdini Agent] UE bridge listening on %s:%s" % (HOST, _STATE["port"]))
    except Exception:
        pass
    return _STATE["port"]
