# -*- coding: utf-8 -*-
"""找 Blender、把 Bridge 启动脚本部署到每个 Blender 版本、启动 Blender。

Bridge（blender_addon/houdini_agent_bridge.py）放进 <Blender 配置>/<版本>/scripts/startup/：Blender 每次启动都会导入它，
它在本机开端口等 Houdini Agent 连接。用户不用安装或勾选任何东西。插件启用时部署（每个进程同步一次，顺带更新），
停用时删掉。已经在运行的 Blender 加载不了新文件，重启一次就好。
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

PLUGIN_ID = "blender"
BRIDGE_FILE = "houdini_agent_bridge.py"
BRIDGE_SRC = Path(__file__).resolve().parent / "blender_addon" / BRIDGE_FILE
MIN_VERSION = (4, 2)
_VER = re.compile(r"^(\d+)\.(\d+)$")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 旧版 Blender 连接器（社区 MCP 服务器）放过的文件：部署时一并清掉
_LEGACY = (("startup", "houdini_agent_blender_mcp.py"), ("addons", "blender_mcp.py"))


def _bridge_rev() -> int:
    m = re.search(r"^REV = (\d+)$", BRIDGE_SRC.read_text(encoding="utf-8"), re.M)
    return int(m.group(1)) if m else 0


BRIDGE_REV = _bridge_rev()


def _run(args: List[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout,
                          creationflags=_NO_WINDOW)


def supported(version: str) -> bool:
    try:
        return tuple(int(x) for x in str(version).split(".")[:2]) >= MIN_VERSION
    except ValueError:
        return False


def config_base() -> Optional[Path]:
    """Blender 的用户配置根目录，下面每个版本一个子目录（4.5、5.1…）。"""
    if os.environ.get("BLENDER_USER_RESOURCES"):
        return None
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
    """版本号 "4.5"：安装目录里和版本同名的资源目录；找不到再跑一次 blender --version。"""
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


_remembered: Dict[str, str] = {}      # 运行时见过的 exe → 版本（便携版不运行时找不到）


def _vkey(v: Optional[str]):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def find_blenders(extra: str = "") -> List[Dict]:
    """[{exe, version, running}]：正在运行的排前面，其余按版本从新到旧。"""
    running = running_executables()
    seen, out = set(), []
    for exe in [extra] + running + list(_remembered) + installed_executables():
        if not exe or not os.path.isfile(exe):
            continue
        key = os.path.normcase(os.path.abspath(exe))
        if key in seen:
            continue
        seen.add(key)
        ver = _remembered.get(exe) or exe_version(exe)
        if ver:
            _remembered[exe] = ver
        out.append({"exe": exe, "version": ver,
                    "running": any(os.path.normcase(os.path.abspath(r)) == key for r in running)})
    out.sort(key=lambda b: (not b["running"], tuple(-x for x in _vkey(b["version"]))))
    return out


def recent_files(limit: int = 8) -> List[Dict]:
    """各版本 config/recent-files.txt 里还存在的 .blend，按修改时间从新到旧。"""
    base = config_base()
    seen, out = set(), []
    if not base or not base.is_dir():
        return out
    for d in base.iterdir():
        f = d / "config" / "recent-files.txt"
        if not (_VER.match(d.name) and f.is_file()):
            continue
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            p = line.strip()
            k = os.path.normcase(p)
            if p and k not in seen and os.path.isfile(p):
                seen.add(k)
                out.append({"path": p, "name": Path(p).name, "mtime": os.path.getmtime(p)})
    out.sort(key=lambda x: -x["mtime"])
    return [{"path": x["path"], "name": x["name"],
             "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(x["mtime"]))} for x in out[:limit]]


# ─────────────────────────── 部署 ───────────────────────────

def target_versions(blenders: List[Dict]) -> List[str]:
    """找到的 Blender 的版本 + 配置目录里已有的版本，只留支持的（4.2+）。"""
    vs = {b["version"] for b in blenders if b.get("version")}
    base = config_base()
    if base and base.is_dir():
        vs |= {d.name for d in base.iterdir() if d.is_dir() and _VER.match(d.name)}
    return sorted((v for v in vs if supported(v)), key=_vkey)


def _put(data: bytes, dst: Path) -> bool:
    try:
        if dst.is_file() and dst.read_bytes() == data:
            return False
    except OSError:
        pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return True


def _remove_legacy(scripts: Path) -> None:
    if not (scripts / "startup" / _LEGACY[0][1]).is_file():
        return
    for sub, name in _LEGACY:
        try:
            (scripts / sub / name).unlink()
        except OSError:
            pass


def _remove_legacy_connector() -> None:
    """旧版本从插件目录装过社区 Blender 连接器（同 id）：内置插件已经取代它。"""
    try:
        from houdini_agent import plugins
        d = plugins.installed_root() / PLUGIN_ID
        if d.is_dir() and "mcp-for-blender" in (d / "plugin.json").read_text(encoding="utf-8", errors="replace"):
            shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass


def deployed_versions() -> List[str]:
    base = config_base()
    if not base or not base.is_dir():
        return []
    return sorted((d.name for d in base.iterdir() if _VER.match(d.name) and (d / "scripts" / "startup" / BRIDGE_FILE).is_file()),
                  key=_vkey)


def deploy(blender_path: str = "") -> Dict:
    """把 Bridge 部署到每个支持的 Blender 版本；返回 {success, result|error}。"""
    base = config_base()
    if base is None:
        return {"success": False, "error": "设置了 BLENDER_USER_RESOURCES，没法按版本部署：请用户把 %s 复制到那个目录的 "
                                           "scripts/startup 下" % BRIDGE_SRC}
    blenders = find_blenders(blender_path)
    versions = target_versions(blenders)
    if not versions:
        return {"success": False, "error": "没找到 Blender 4.2 或更新版本。请用户安装，或给出 blender.exe 的完整路径（blender_path）。"}
    data = BRIDGE_SRC.read_bytes()
    ok, failed = [], []
    for v in versions:
        scripts = base / v / "scripts"
        try:
            _put(data, scripts / "startup" / BRIDGE_FILE)
            _remove_legacy(scripts)
            ok.append(v)
        except OSError as e:
            failed.append("%s：%s" % (v, e))
    _remove_legacy_connector()
    lines = []
    if ok:
        lines.append("Bridge 已部署到 Blender %s：每次启动 Blender 自动连上，用户不用安装或勾选。" % ", ".join(ok))
    if failed:
        lines.append("部署失败：%s" % "; ".join(failed))
    from houdini_agent.plugins.blender import client
    running = [b for b in blenders if b["running"]]
    if running and not client.discover():
        lines.append("正在运行的 Blender 是部署前打开的：请用户保存后重启一次。")
    return {"success": bool(ok), ("result" if ok else "error"): "\n".join(lines)}


def remove_files() -> List[str]:
    base, removed = config_base(), []
    if not base or not base.is_dir():
        return removed
    for d in base.iterdir():
        f = d / "scripts" / "startup" / BRIDGE_FILE
        if _VER.match(d.name) and f.is_file():
            try:
                f.unlink()
                removed.append(d.name)
            except OSError:
                pass
    return removed


# ─────────────────────────── 随插件启停同步 ───────────────────────────

_sync_lock = threading.Lock()
_synced: Optional[bool] = None


def _enabled() -> bool:
    try:
        from houdini_agent import plugins
        return plugins.is_enabled(PLUGIN_ID)
    except Exception:
        return False


def _sync(on: bool) -> None:
    try:
        r = deploy() if on else {"result": "removed from %s" % remove_files()}
        print("[blender] %s" % (r.get("result") or r.get("error")))
    except Exception as e:
        print("[blender] sync failed: %s" % e)


def sync_async(on: Optional[bool] = None) -> None:
    """启用时后台部署一次（每个进程一次，顺带更新 Bridge），停用时删掉。"""
    global _synced
    on = _enabled() if on is None else on
    with _sync_lock:
        if _synced == on:
            return
        first, _synced = _synced is None, on
    if first and not on and not deployed_versions():
        return
    threading.Thread(target=_sync, args=(on,), daemon=True, name="blender-sync").start()


# ─────────────────────────── 启动 ───────────────────────────

def pick_exe(exe: str = "") -> Optional[Dict]:
    blenders = [b for b in find_blenders(exe) if supported(b.get("version") or "")]
    if exe:
        key = os.path.normcase(os.path.abspath(exe))
        return next((b for b in blenders if os.path.normcase(os.path.abspath(b["exe"])) == key), None)
    return max(blenders, key=lambda b: _vkey(b["version"]), default=None)


def launch(file: str = "", exe: str = "") -> Dict:
    b = pick_exe(exe)
    if b is None:
        raise RuntimeError("没找到 Blender 4.2 或更新版本" + ("：%s" % exe if exe else ""))
    if b["version"] not in deployed_versions():
        r = deploy(b["exe"])
        if not r.get("success"):
            raise RuntimeError(r.get("error") or "部署 Bridge 失败")
    args = [b["exe"]] + ([file] if file else [])
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0x8)
    proc = subprocess.Popen(args, cwd=str(Path(b["exe"]).parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    return {"blender": b, "pid": proc.pid, "proc": proc}


def launch_and_wait(file: str = "", exe: str = "", wait: bool = True, progress=None, should_stop=None) -> Dict:
    from houdini_agent.plugins.blender import client
    try:
        started = launch(file, exe)
    except Exception as e:
        return {"success": False, "error": str(e)}
    b, proc = started["blender"], started["proc"]
    what = "已用 Blender %s 打开%s" % (b["version"], " " + file if file else "")
    if not wait:
        return {"success": True, "result": what + "。启动完成后用 blender_status 确认。"}
    if progress:
        progress("等 Blender 启动并连上")
    deadline = time.time() + 180
    while time.time() < deadline:
        for x in client.discover():
            if int(x.get("pid") or 0) == proc.pid:
                client.select(x["port"])
                return {"success": True, "result": "%s，已连接（端口 %s）。" % (what, x["port"])}
        if proc.poll() is not None:
            return {"success": False, "error": "%s，但 Blender 退出了（退出码 %s）" % (what, proc.returncode)}
        if should_stop is not None and should_stop():
            return {"success": False, "error": "用户已停止等待。%s，稍后用 blender_status 查看。" % what}
        time.sleep(1.0)
    return {"success": True, "result": "%s。等了 3 分钟还没连上，稍后用 blender_status 确认。" % what}
