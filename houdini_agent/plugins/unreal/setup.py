# -*- coding: utf-8 -*-
"""App 侧：找 UE 安装、让 UE 加载 Houdini Agent Bridge、启动 UE。

UE 启动时会执行 UE_PYTHONPATH 里每个目录下的 init_unreal.py（已在 5.7 上验证）。
两种接入方式，都不改动用户的工程：
  - launch：由我们启动 UE，只给这个进程设 UE_PYTHONPATH
  - install_env：把 bridge 目录写进当前用户的 UE_PYTHONPATH 环境变量，之后从任何地方
    （Epic 启动器、双击 .uproject）打开的 UE 都会加载（已运行的启动器要重开一次才拿到新变量）
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

ENV_VAR = "UE_PYTHONPATH"


def _python_root() -> Path:
    """含 houdini_agent 包的目录（UE 里 import houdini_agent 用；打包运行时是 bridge_payload）。"""
    import houdini_agent
    from houdini_agent.launcher.houdini_discovery import _bridge_python_root
    return _bridge_python_root(Path(houdini_agent.__file__).resolve().parents[1])


def boot_dir() -> Path:
    """UE 要加载的 init_unreal.py 所在目录。"""
    return _python_root() / "houdini_agent" / "plugins" / "unreal" / "ue_boot"


# ─────────────────────────── 引擎安装 ───────────────────────────

def find_engines() -> List[dict]:
    """已安装的 UE：Epic 启动器版本（注册表 + LauncherInstalled.dat）与源码编译版（HKCU Builds，按 GUID）。"""
    out, seen = [], set()

    def add(version, path, source, key=""):
        p = Path(path)
        exe = p / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe"
        if not exe.is_file() or str(exe).lower() in seen:
            return
        seen.add(str(exe).lower())
        out.append({"version": str(version), "path": str(p), "editor": str(exe), "source": source, "key": key or str(version)})

    if sys.platform == "win32":
        import winreg
        for hive, sub, src in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EpicGames\Unreal Engine", "launcher"),):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    i = 0
                    while True:
                        try:
                            ver = winreg.EnumKey(k, i)
                        except OSError:
                            break
                        i += 1
                        try:
                            with winreg.OpenKey(k, ver) as vk:
                                add(ver, winreg.QueryValueEx(vk, "InstalledDirectory")[0], src)
                        except OSError:
                            pass
            except OSError:
                pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Epic Games\Unreal Engine\Builds") as k:
                i = 0
                while True:
                    try:
                        key, path, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    add(_source_build_version(path) or "source", path, "source", key)
        except OSError:
            pass
    dat = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Epic" / "UnrealEngineLauncher" / "LauncherInstalled.dat"
    try:
        for it in json.loads(dat.read_text(encoding="utf-8")).get("InstallationList", []):
            if str(it.get("AppName", "")).startswith("UE_"):
                add(it["AppName"][3:], it.get("InstallLocation", ""), "launcher")
    except Exception:
        pass
    out = [e for e in out if _major(e["version"]) >= 5 or e["source"] == "source"]
    out.sort(key=lambda e: _ver_key(e["version"]), reverse=True)
    return out


def _source_build_version(path) -> str:
    f = Path(path) / "Engine" / "Build" / "Build.version"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return "%s.%s" % (d.get("MajorVersion"), d.get("MinorVersion"))
    except Exception:
        return ""


def _major(v) -> int:
    try:
        return int(str(v).split(".")[0])
    except ValueError:
        return 0


def _ver_key(v):
    out = []
    for p in str(v).split("."):
        out.append(int(p) if p.isdigit() else 0)
    return out


def engine_for_project(project: str, engines: Optional[List[dict]] = None) -> Optional[dict]:
    """按 .uproject 的 EngineAssociation（版本号或源码版 GUID）挑引擎；没写就用最新的。"""
    engines = engines if engines is not None else find_engines()
    assoc = ""
    try:
        assoc = str(json.loads(Path(project).read_text(encoding="utf-8-sig")).get("EngineAssociation") or "")
    except Exception:
        pass
    if assoc:
        for e in engines:
            if e["key"].strip("{}").lower() == assoc.strip("{}").lower() or e["version"] == assoc:
                return e
        return None
    return engines[0] if engines else None


# ─────────────────────────── UE_PYTHONPATH ───────────────────────────

def _user_env() -> str:
    if sys.platform != "win32":
        return os.environ.get(ENV_VAR, "")
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, ENV_VAR)[0] or "")
    except OSError:
        return ""


def _contains(value: str, path: Path) -> bool:
    want = os.path.normcase(os.path.normpath(str(path)))
    return any(os.path.normcase(os.path.normpath(p)) == want for p in value.split(os.pathsep) if p.strip())


def env_installed() -> bool:
    return _contains(_user_env(), boot_dir())


def install_env() -> str:
    """把 bridge 目录追加到当前用户的 UE_PYTHONPATH（保留已有内容），并通知系统环境变量已变。"""
    if sys.platform != "win32":
        raise RuntimeError("only supported on Windows")
    import winreg
    cur = _user_env()
    target = str(boot_dir())
    if _contains(cur, Path(target)):
        return cur
    # 去掉旧安装位置留下的同名目录，再追加当前的
    parts = [p for p in cur.split(os.pathsep) if p.strip() and not p.rstrip("\\/").endswith(os.path.join("unreal", "ue_boot"))]
    new = os.pathsep.join(parts + [target])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, ENV_VAR, 0, winreg.REG_EXPAND_SZ, new)
    try:
        import ctypes
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)
    except Exception:
        pass
    return new


def launch(project: str = "", engine: Optional[dict] = None) -> dict:
    """启动 UE 编辑器（可带工程），只给这个进程设 UE_PYTHONPATH。返回所用引擎。"""
    if project and not Path(project).is_file():
        raise FileNotFoundError(project)
    engine = engine or (engine_for_project(project) if project else (find_engines() or [None])[0])
    if engine is None:
        raise RuntimeError("找不到能打开这个工程的 UE 引擎" if project else "没有找到 UE 5.x 安装")
    env = dict(os.environ)
    cur = env.get(ENV_VAR, "")
    if not _contains(cur, boot_dir()):
        env[ENV_VAR] = os.pathsep.join([p for p in (cur, str(boot_dir())) if p])
    env["HAGENT_REPO"] = str(_python_root())
    args = [engine["editor"]] + ([str(Path(project).resolve())] if project else [])
    subprocess.Popen(args, cwd=str(Path(engine["editor"]).parent), env=env)
    return engine


def wait_for_bridge(project: str = "", timeout: float = 240.0, exclude_pids=(), poll: float = 3.0) -> Optional[dict]:
    """等一个（打开指定工程的、且不是 exclude_pids 里的）UE 编辑器连上 Bridge 并能执行工具。
    返回它的 ping 信息；超时返回 None。编辑器第一次打开工程要编译着色器，可能要几分钟。"""
    import time
    from houdini_agent.plugins.unreal import client
    want = os.path.normcase(os.path.normpath(project)) if project else ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for inst in client.discover():
            if inst.get("pid") in exclude_pids:
                continue
            p = os.path.normcase(os.path.normpath(str(inst.get("project") or "")))
            if want and p != want:
                continue
            if not inst.get("unresponsive") and (inst.get("main_lag") is None or inst["main_lag"] < 10):
                client.select(inst["port"])
                return inst
        time.sleep(poll)
    return None


def running_editors() -> List[int]:
    """正在运行的 UnrealEditor 进程 pid（不管有没有加载 Bridge）。"""
    if sys.platform != "win32":
        return []
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq UnrealEditor.exe", "/FO", "CSV", "/NH"],
                             capture_output=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        out = out.decode("mbcs" if sys.platform == "win32" else "utf-8", errors="replace")   # 中文系统是 GBK
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        cols = [c.strip('"') for c in line.split('","')]
        if len(cols) > 1 and cols[1].strip('"').isdigit():
            pids.append(int(cols[1].strip('"')))
    return pids
