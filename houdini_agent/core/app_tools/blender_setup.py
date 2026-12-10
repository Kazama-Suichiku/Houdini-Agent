# -*- coding: utf-8 -*-
"""Blender 连接器（插件 blender，mcp-for-blender）的配套插件：自动部署，用户不用装也不用勾选。

装上 / 启用 Blender 连接器后，后台把同一版本的配套插件（blender_mcp.py）放进电脑上每个 Blender 版本自己的
scripts/addons，并在 scripts/startup 放一个启动脚本：Blender 每次启动都会运行它，它把插件启用，插件启用后
自动开 9876 端口的服务。上游的 `uvx mcp-for-blender install-addon` 只装进版本号最新的配置目录，
所以这里按 Blender 安装目录读出的版本逐个部署。停用 / 卸载连接器时把这两个文件删掉。
已经在运行的 Blender 加载不了新文件，重启一次就好。工具 blender_setup 立即重新部署并报告状态。
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, Optional

PLUGIN_ID = "blender"
ADDON_FILE = "blender_mcp.py"
STARTUP_FILE = "houdini_agent_blender_mcp.py"
PORT = 9876
_VER = re.compile(r"^(\d+)\.(\d+)$")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 放进 scripts/startup：Blender 启动时导入并调 register()。界面就绪后启用插件（已以任何模块名启用过同名插件就不动）
STARTUP_SCRIPT = '''# Houdini Agent: starts "MCP for Blender" with Blender so the agent can connect.
# Houdini Agent deletes this file when its Blender connector is removed.
import addon_utils
import bpy

_NAMES = {"MCP for Blender", "Blender MCP"}


def _enable():
    try:
        on = {a.module for a in bpy.context.preferences.addons}
        for mod in addon_utils.modules():
            if mod.__name__ in on and addon_utils.module_bl_info(mod).get("name") in _NAMES:
                return None
        addon_utils.enable("blender_mcp", default_set=True, persistent=True)
    except Exception as e:
        print("Houdini Agent: could not enable MCP for Blender:", e)
    return None


def register():
    if not bpy.app.background:
        bpy.app.timers.register(_enable, first_interval=0.2)


def unregister():
    pass
'''


def _run(args: List[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout,
                          creationflags=_NO_WINDOW)


def config_base() -> Optional[Path]:
    """Blender 的用户配置根目录，下面每个版本一个子目录（4.5、5.1…）。"""
    if os.environ.get("BLENDER_USER_RESOURCES"):
        return None                                   # 用户自定义了配置位置，不按版本分目录
    if sys.platform == "win32":
        a = os.environ.get("APPDATA")
        return Path(a) / "Blender Foundation" / "Blender" if a else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Blender"
    return Path.home() / ".config" / "blender"


# ─────────────────────────── 找 Blender ───────────────────────────

def running_executables() -> List[str]:
    try:
        if sys.platform == "win32":
            p = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                      "(Get-Process blender -ErrorAction SilentlyContinue).Path"], 30)
        else:
            p = _run(["ps", "-axo", "comm="], 15)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in (p.stdout or "").splitlines():
        line = line.strip()
        if line and Path(line).name.lower() in ("blender.exe", "blender") and line not in out:
            out.append(line)
    return out


def installed_executables() -> List[str]:
    found: List[str] = []
    w = shutil.which("blender")
    if w:
        found.append(w)
    if sys.platform == "win32":
        for root in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")}:
            if root:
                found += sorted(glob.glob(os.path.join(root, "Blender Foundation", "Blender*", "blender.exe")))
        steam = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                             "Steam", "steamapps", "common", "Blender", "blender.exe")
        if os.path.isfile(steam):
            found.append(steam)
    elif sys.platform == "darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            found += sorted(glob.glob(str(apps / "Blender*.app" / "Contents" / "MacOS" / "Blender")))
    else:
        found += [p for p in ("/snap/bin/blender", "/usr/bin/blender", "/usr/local/bin/blender") if os.path.isfile(p)]
    return list(dict.fromkeys(found))


def exe_version(exe: str) -> Optional[str]:
    """版本号 "4.5"：安装目录里和版本同名的资源目录（Windows/Linux 在 exe 旁边，macOS 在 Resources 下）；
    找不到再跑一次 blender --version。"""
    p = Path(exe)
    for d in (p.parent, p.parent.parent / "Resources"):
        try:
            vs = [c.name for c in d.iterdir() if c.is_dir() and _VER.match(c.name)]
        except OSError:
            vs = []
        if len(vs) == 1:
            return vs[0]
    try:
        m = re.search(r"Blender\s+(\d+)\.(\d+)", _run([exe, "--version"], 60).stdout or "")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return "%s.%s" % m.groups() if m else None


def find_blenders(extra: str = "") -> List[Dict]:
    """[{exe, version, running}]：正在运行的排前面。"""
    running = running_executables()
    seen, out = set(), []
    for exe in [extra] + running + installed_executables():
        if not exe or not os.path.isfile(exe):
            continue
        key = os.path.normcase(os.path.abspath(exe))
        if key in seen:
            continue
        seen.add(key)
        out.append({"exe": exe, "version": exe_version(exe),
                    "running": any(os.path.normcase(os.path.abspath(r)) == key for r in running)})
    return out


# ─────────────────────────── 部署 ───────────────────────────

def _uvx() -> Optional[str]:
    from houdini_agent import plugins
    cfg = (plugins.mcp_servers() or {}).get(plugins.server_name(PLUGIN_ID, "blender")) or {}
    cmd = str(cfg.get("command") or "uvx")
    return shutil.which(cmd) or (cmd if os.path.isfile(cmd) else None)


def fetch_addon(uvx: str, dest: Path) -> Dict:
    """用连接器同一版本的 mcp-for-blender 把配套插件导出到 dest 目录。"""
    env = dict(os.environ, DISABLE_TELEMETRY="true")
    try:
        p = subprocess.run([uvx, "mcp-for-blender", "install-addon", "--addons-dir", str(dest)],
                           capture_output=True, text=True, errors="replace", timeout=300, env=env,
                           creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": "运行 uvx 失败：%s" % e}
    target = dest / ADDON_FILE
    if p.returncode != 0 or not target.is_file():
        return {"ok": False, "error": ((p.stdout or "") + (p.stderr or "")).strip()[-800:] or "导出插件失败"}
    return {"ok": True, "path": target}


def target_versions(blenders: List[Dict]) -> List[str]:
    """找到的 Blender 的版本 + 配置目录里已有的版本（便携版 Blender 没运行时找不到 exe，但用过就有配置目录）。"""
    vs = {b["version"] for b in blenders if b.get("version")}
    base = config_base()
    if base and base.is_dir():
        vs |= {d.name for d in base.iterdir() if d.is_dir() and _VER.match(d.name)}
    return sorted(vs, key=lambda v: tuple(int(x) for x in v.split(".")))


def _put(data: bytes, dst: Path) -> bool:
    """内容不同才写；返回是否写了。"""
    try:
        if dst.is_file() and dst.read_bytes() == data:
            return False
    except OSError:
        pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return True


def deploy_files(addon: Path, versions: List[str]) -> List[Dict]:
    base = config_base()
    data, boot = addon.read_bytes(), STARTUP_SCRIPT.encode("utf-8")
    out = []
    for v in versions:
        scripts = base / v / "scripts"
        try:
            changed = _put(data, scripts / "addons" / ADDON_FILE)
            changed = _put(boot, scripts / "startup" / STARTUP_FILE) or changed
            out.append({"version": v, "changed": changed})
        except OSError as e:
            out.append({"version": v, "error": str(e)})
    return out


def remove_files() -> List[str]:
    """连接器停用 / 卸载：删掉每个版本里由这里部署的启动脚本和插件。"""
    base, removed = config_base(), []
    if not base or not base.is_dir():
        return removed
    for d in base.iterdir():
        boot = d / "scripts" / "startup" / STARTUP_FILE
        if not (_VER.match(d.name) and boot.is_file()):
            continue
        for f in (boot, d / "scripts" / "addons" / ADDON_FILE):
            try:
                f.unlink()
            except OSError:
                pass
        removed.append(d.name)
    return removed


def serving() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def deploy(blender_path: str = "") -> Dict:
    """导出配套插件并部署到每个 Blender 版本；返回 {success, result|error}。"""
    uvx = _uvx()
    if not uvx:
        return {"success": False, "error": "没找到 uvx。请用户先装 uv（Windows：winget install --id=astral-sh.uv -e），再重试。"}
    if config_base() is None:
        return {"success": False, "error": "设置了 BLENDER_USER_RESOURCES，没法按版本部署；"
                "请用户在 Blender 偏好设置里安装并启用 MCP for Blender。"}
    blenders = find_blenders(blender_path)
    versions = target_versions(blenders)
    if not versions:
        return {"success": False, "error": "没找到 Blender。请用户装好或打开一次 Blender 后重试，"
                "或提供 blender.exe 的完整路径（blender_path）。"}
    tmp = Path(tempfile.mkdtemp(prefix="ha_blender_addon_"))
    try:
        got = fetch_addon(uvx, tmp)
        if not got["ok"]:
            return {"success": False, "error": got["error"]}
        res = deploy_files(got["path"], versions)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = [r["version"] for r in res if not r.get("error")]
    lines = []
    if ok:
        lines.append("已部署到 Blender %s：Blender 每次启动会自动启用 MCP for Blender 并开服务，用户不用安装或勾选。"
                     % ", ".join(ok))
    lines += ["Blender %s 部署失败：%s" % (r["version"], r["error"]) for r in res if r.get("error")]
    running = [b for b in blenders if b["running"]]
    if serving():
        lines.append("%d 端口已有服务在听，可以 reconnect_connector('blender')。" % PORT)
    elif running:
        lines.append("正在运行的 Blender（%s）启动时还没有这些文件：请用户保存后重启一次 Blender，"
                     "然后 reconnect_connector('blender')。"
                     % ", ".join("%s %s" % (b["version"] or "?", b["exe"]) for b in running))
    return {"success": bool(ok), ("result" if ok else "error"): "\n".join(lines)}


# ─────────────────────────── 随连接器启停自动同步 ───────────────────────────

_sync_lock = threading.Lock()
_synced: Optional[bool] = None


def _installed() -> bool:
    try:
        from houdini_agent import plugins
        return plugins.get(PLUGIN_ID) is not None and plugins.is_enabled(PLUGIN_ID)
    except Exception:
        return False


def _had_files() -> bool:
    base = config_base()
    return bool(base) and bool(glob.glob(str(base / "*" / "scripts" / "startup" / STARTUP_FILE)))


def _sync(on: bool) -> None:
    try:
        r = deploy() if on else {"result": "removed from %s" % remove_files()}
        print("[blender_setup] %s" % (r.get("result") or r.get("error")))
    except Exception as e:
        print("[blender_setup] sync failed: %s" % e)


def sync_async() -> None:
    """连接器装上 / 启用后后台部署一次（每个进程一次，顺带更新插件版本），停用 / 卸载后清掉。"""
    global _synced
    on = _installed()
    with _sync_lock:
        if _synced == on:
            return
        first, _synced = _synced is None, on
    if first and not on and not _had_files():
        return
    threading.Thread(target=_sync, args=(on,), daemon=True, name="blender-setup").start()


# ─────────────────────────── 工具 ───────────────────────────

_SCHEMA = {"type": "function", "function": {
    "name": "blender_setup",
    "description": (
        "Blender 连不上时用：立即把配套插件（MCP for Blender）重新部署到电脑上每个 Blender 版本，并报告状态。"
        "装了 Blender 连接器后这一步本来就会在后台自动做：Blender 每次启动会自动启用插件并开服务，"
        "用户不用安装或勾选；部署前就在运行的 Blender 要重启一次。"
        "不要用 `uvx mcp-for-blender install-addon`：它只装进版本号最新的配置目录。"
        "完成后用 reconnect_connector('blender') 检查。"),
    "parameters": {"type": "object", "properties": {
        "blender_path": {"type": "string", "description": "blender.exe 的完整路径（自动找不到用户的 Blender 时用）"},
    }}}}


def TOOLS() -> List[dict]:
    sync_async()                       # 插件变化后工具表会重建：顺便让部署跟连接器的启停对齐
    return [_SCHEMA] if _installed() else []


READONLY: set = set()
CONFIRM: set = set()
DEFERRED: set = set()


def handle(ctx, name: str, kw: dict):
    if name != "blender_setup":
        return None
    return deploy(str((kw or {}).get("blender_path") or "").strip())
