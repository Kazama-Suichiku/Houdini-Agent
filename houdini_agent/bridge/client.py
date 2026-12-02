# -*- coding: utf-8 -*-
"""Small localhost JSON-lines client for the Houdini Agent bridge."""

import json
import os
import socket
import uuid
from pathlib import Path


DEFAULT_HOST = "127.0.0.1"
_FALLBACK_PORT = 45172


def port_file():
    """服务器启动后把【实际】监听端口写到这里，供客户端发现。
    当默认端口被其它程序占用、服务器自动顺延到别的端口时，客户端据此仍能连上。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "HoudiniAgent" / "bridge.port"


def bridges_dir():
    """多实例发现目录：每个启动的 Houdini Bridge 写入 <pid>.json，互不覆盖。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "HoudiniAgent" / "bridges"


def registered_ports():
    """读取所有已登记的 Bridge 实例端口（按修改时间新到旧，去重）。"""
    d = bridges_dir()
    if not d.is_dir():
        return []
    entries = []
    for f in d.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            p = int(data.get("port") or 0)
            if 0 < p < 65536:
                entries.append((f.stat().st_mtime, p))
        except Exception:
            continue
    entries.sort(reverse=True)
    seen, out = set(), []
    for _, p in entries:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _read_port_file():
    try:
        return int(port_file().read_text(encoding="utf-8").strip())
    except Exception:
        return None


def resolve_port():
    """端口解析优先级：环境变量 HAGENT_BRIDGE_PORT > 服务器写下的发现文件 > 默认 45172。"""
    env = os.environ.get("HAGENT_BRIDGE_PORT")
    if env:
        try:
            return int(env)
        except ValueError:
            pass
    disc = _read_port_file()
    if disc:
        return disc
    return _FALLBACK_PORT


# 向后兼容：模块级常量（server.py 等仍引用）。环境变量优先，否则用默认。
DEFAULT_PORT = int(os.environ.get("HAGENT_BRIDGE_PORT") or _FALLBACK_PORT)


class BridgeBusyError(RuntimeError):
    """Houdini 主线程忙（模态对话框/长 cook），server 互斥拒绝（响应带 busy:True）。
    与"连接丢失"是两回事：连接是好的，稍等重试即可——上层不应按断连处理
    （不重连、不给模型发"连接已断开"的误导信息）。"""

    def __init__(self, message=""):
        super().__init__(message or "Houdini is busy")
        self.busy = True


class BridgeClient:
    def __init__(self, host=DEFAULT_HOST, port=None, connect_timeout=0.25, request_timeout=180.0):
        self.host = host
        # port=None → 每次请求动态解析（env > 发现文件 > 默认），以适配服务器自动换端口；
        # 显式传入端口则固定使用该端口。
        self._fixed_port = int(port) if port is not None else None
        self.connect_timeout = float(connect_timeout)
        self.request_timeout = float(request_timeout)

    @property
    def port(self):
        return self._fixed_port if self._fixed_port is not None else resolve_port()

    def request(self, action, payload=None, timeout=None):
        msg = {
            "id": uuid.uuid4().hex,
            "action": action,
            "payload": payload or {},
        }
        raw = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        # connect_timeout 0.25s 太短：忙碌监听器会 250ms 内被误判死亡。
        # 2s + 一次重试（仅限建连阶段，未发送任何字节，无副作用）能区分"忙"和"死"。
        ct = max(float(self.connect_timeout or 0.25), 2.0)
        data = b""
        last_err = None
        for attempt in (0, 1):
            try:
                # 建连阶段（无副作用，可安全重试）
                sock = socket.create_connection((self.host, self.port), timeout=ct)
                break
            except (ConnectionRefusedError, socket.timeout) as e:
                last_err = e
                if attempt == 0:
                    continue
                raise
        try:
            sock.settimeout(float(timeout or self.request_timeout))
            sock.sendall(raw)
            while not data.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                if len(data) > 16 * 1024 * 1024:
                    raise RuntimeError("bridge 响应超过 16MB，已中止（防失控内存）")
                data += chunk
        finally:
            try:
                sock.close()
            except Exception:
                pass
        if not data:
            raise RuntimeError("bridge 连接已断开（无响应）: %r" % last_err)
        try:
            res = json.loads(data.decode("utf-8", "replace"))
        except json.JSONDecodeError as e:
            raise RuntimeError("bridge 响应损坏（JSON 解析失败）: %s" % e)
        if not res.get("success"):
            err = str(res.get("error") or "bridge request failed")
            tb = res.get("traceback")
            if tb:
                err += "\n[server traceback]\n" + str(tb)[:800]
            if res.get("busy"):
                raise BridgeBusyError(err)
            raise RuntimeError(err)
        return res.get("result")

    def ping(self):
        """存活探测。新版 Bridge 在 socket 线程直接回答（含 main_lag / running_tool），主线程忙也秒回。"""
        try:
            return self.request("ping", timeout=2.0)
        except Exception:
            return None

    def execute_tool(self, name, args=None):
        args = args or {}
        timeout = None
        if name == "execute_python":
            # 代码自己的超时（最多 600s）之外再留余量，免得 App 先断开、Houdini 还在跑
            try:
                timeout = max(self.request_timeout, min(float(args.get("timeout") or 120), 600.0) + 30.0)
            except (TypeError, ValueError):
                timeout = None
        return self.request("execute_tool", {"name": name, "args": args}, timeout=timeout)

    def app_exec(self, code, timeout=120.0, undo_label=""):
        """App 内部受信代码（见 bridge/app_exec.py）。旧版桥没有该 action 时
        抛 RuntimeError('unknown action: app_exec')——调用方提示用户重启 Houdini。"""
        return self.request("app_exec", {"code": code, "undo_label": undo_label},
                            timeout=float(timeout or 120.0))

    def undo_node_op(self, ctx):
        return self.request("undo_node_op", ctx or {}, timeout=30.0)

    def shutdown_houdini(self, save="auto", save_path=None):
        """graceful 关闭 Houdini 实例（save=auto/save_as/false）。注意：桥随
        Houdini 退出而消失，响应按正常返回处理（hou.exit 异步生效，客户端随后
        自行轮询确认）。"""
        return self.request("shutdown_houdini",
                            {"save": save, "save_path": save_path or ""},
                            timeout=60.0)
    def scene_context(self):
        try:
            return self.request("scene_context", timeout=2.0)
        except Exception:
            return None

    def export_items(self, node_paths, file_path):
        return self.request("export_items", {
            "node_paths": list(node_paths or []),
            "file_path": str(file_path or ""),
        }, timeout=60.0)

    def import_items(self, parent_path, file_path, create_parent=True):
        return self.request("import_items", {
            "parent_path": str(parent_path or "/obj"),
            "file_path": str(file_path or ""),
            "create_parent": bool(create_parent),
        }, timeout=60.0)
