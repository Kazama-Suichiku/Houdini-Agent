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


def plugin_key(version: str) -> str:
    """引擎版本 → 辅助插件的编译目录名（主.次，如 5.7）：同一次版本内的热修复共用一份二进制。"""
    parts = str(version).split(".")
    return ".".join(parts[:2])


def helper_plugin(engine: dict) -> Optional[Path]:
    """这个引擎版本的 HoudiniAgentUE 辅助插件（预编译）；没有对应版本时返回 None。"""
    p = Path(__file__).resolve().parent / "ue_plugin_bin" / plugin_key(engine.get("version", "")) / "HoudiniAgentUE" / "HoudiniAgentUE.uplugin"
    return p if p.is_file() else None


def runtime_helper_plugin(engine: dict) -> Optional[Path]:
    """UE 实际加载的辅助插件：随 Agent 带的那份复制到用户数据目录（按内容哈希分目录）后的路径。
    UE 运行时会锁住插件 DLL；直接从安装目录加载会让应用更新替换不了这个文件。
    复制失败时返回 None（这次启动不带辅助插件，也不去锁安装目录）。"""
    src = helper_plugin(engine)
    if src is None:
        return None
    import hashlib
    import shutil
    from houdini_agent.utils.app_dirs import data_root
    src_dir = src.parent
    h = hashlib.sha256()
    try:
        for f in sorted(p for p in src_dir.rglob("*") if p.is_file()):
            h.update(f.relative_to(src_dir).as_posix().encode("utf-8"))
            h.update(f.read_bytes())
    except OSError:
        return None
    root = data_root() / "ue_plugin"
    name = "%s-%s" % (plugin_key(engine.get("version", "")), h.hexdigest()[:12])
    dest = root / name / src_dir.name
    if not (dest / src.name).is_file():
        tmp = root / (name + ".tmp%d" % os.getpid())
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.copytree(src_dir, tmp / src_dir.name)
            shutil.rmtree(root / name, ignore_errors=True)       # 上次没复制完整的
            os.replace(tmp, root / name)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)
            if not (dest / src.name).is_file():
                return None
    # 旧版本留下的副本：没被正在运行的 UE 锁住的删掉
    prefix = plugin_key(engine.get("version", "")) + "-"
    for old in root.iterdir():
        if old.is_dir() and old.name.startswith(prefix) and old.name != name:
            shutil.rmtree(old, ignore_errors=True)
    return dest / src.name


def bundled_helper_version(engine_version: str) -> str:
    """随 Agent 带的辅助插件版本（.uplugin 的 VersionName，与 C++ GetVersion 一致）；没有这个引擎的编译版时为空。"""
    p = helper_plugin({"version": engine_version})
    if p is None:
        return ""
    try:
        return str(json.loads(p.read_text(encoding="utf-8")).get("VersionName", ""))
    except (OSError, ValueError):
        return ""


def helper_versions() -> List[str]:
    """已编译的辅助插件版本（ue_plugin_bin 下的 主.次 目录）。"""
    d = Path(__file__).resolve().parent / "ue_plugin_bin"
    return sorted(p.name for p in d.iterdir() if (p / "HoudiniAgentUE" / "HoudiniAgentUE.uplugin").is_file()) if d.is_dir() else []


def launch(project: str = "", engine: Optional[dict] = None, level: str = ""):
    """启动 UE 编辑器（可带工程，level=/Game/... 时直接打开这个关卡），只给这个进程设 UE_PYTHONPATH。返回 (所用引擎, 进程)。"""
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
    if project and level:
        args.append(level)
    helper = runtime_helper_plugin(engine)
    if helper is not None:
        args.append("-PLUGIN=%s" % helper)      # 只对这次启动加载辅助插件，不改引擎和工程
    proc = subprocess.Popen(args, cwd=str(Path(engine["editor"]).parent), env=env)
    return engine, proc


class StartupLog:
    """增量读工程日志（<工程>/Saved/Logs/<工程名>.log），判断 UE 启动到哪一步、有没有失败。
    UE 启动时会把上次的日志改名备份再新建，所以只认启动之后写过的文件。"""

    STAGES = (   # (日志里出现的文字, 阶段说明)，越往后越接近完成
        ("LogShaderCompilers", "正在编译着色器（新工程首次打开或启用了新插件时会比较久）"),
        ("Engine is initialized", "引擎已初始化，正在打开编辑器"),
        ("Total Editor Startup Time", "编辑器已打开，等待 Houdini Agent Bridge 启动"),
        ("[Houdini Agent] UE bridge listening", "Bridge 已启动，正在连接"),
    )

    def __init__(self, project: str, since: float):
        self.path = (Path(project).parent / "Saved" / "Logs" / ("%s.log" % Path(project).stem)) if project else None
        self.since, self.offset, self.seen = since, 0, set()
        self.started, self.failure = False, ""

    def poll(self) -> None:
        p = self.path
        try:
            if p is None or not p.is_file() or p.stat().st_mtime < self.since - 2:
                return
            if p.stat().st_size < self.offset:
                self.offset = 0
            with open(p, "rb") as f:
                f.seek(self.offset)
                chunk = f.read()
            self.offset += len(chunk)
        except OSError:
            return
        text = chunk.decode("utf-8", "replace")
        self.started = self.started or bool(text.strip())
        for key, _ in self.STAGES:
            if key in text:
                self.seen.add(key)
        if not self.failure:
            for line in text.splitlines():
                if "[Houdini Agent] UE bridge failed to start" in line:
                    self.failure = "UE 里的 Houdini Agent Bridge 启动失败：" + line.split("failed to start:", 1)[-1].strip()
                elif "=== Critical error: ===" in line or "Fatal error!" in line:
                    self.failure = "UE 崩溃了"
                if self.failure:
                    break

    def stage(self) -> str:
        for key, text in reversed(self.STAGES):
            if key in self.seen:
                return text
        return "正在初始化引擎（加载模块与插件）" if self.started else "UE 进程已启动，等待它写出日志"


def wait_for_bridge(project: str = "", timeout: float = 600.0, exclude_pids=(), poll: float = 2.0,
                    proc=None, progress=None, should_stop=None) -> tuple:
    """等一个（打开指定工程的、且不是 exclude_pids 里的）UE 编辑器连上 Bridge 并能执行工具。
    返回 (状态, 信息)：("connected", ping) / ("failed", 原因) / ("stopped", "") / ("timeout", 最后阶段)。
    progress(text) 报启动阶段；进程退出、日志里出现 Bridge 启动失败或崩溃时立刻返回 failed，不干等到超时。"""
    import time
    from houdini_agent.plugins.unreal import client
    want = os.path.normcase(os.path.normpath(project)) if project else ""
    t0 = time.time()
    log = StartupLog(project, t0)
    last = None
    while time.time() - t0 < timeout:
        for inst in client.discover():
            if inst.get("pid") in exclude_pids:
                continue
            p = os.path.normcase(os.path.normpath(str(inst.get("project") or "")))
            if want and p != want:
                continue
            if not inst.get("unresponsive") and (inst.get("main_lag") is None or inst["main_lag"] < 10):
                client.select(inst["port"])
                return "connected", inst
        log.poll()
        if log.failure:
            return "failed", "%s（日志：%s）" % (log.failure, log.path)
        if proc is not None and proc.poll() is not None:
            return "failed", "UE 进程退出了（退出码 %s）%s" % (proc.returncode, ("，日志：%s" % log.path) if log.path else "")
        if should_stop is not None and should_stop():
            return "stopped", ""
        if progress is not None:
            now = log.stage()          # 已运行时长界面那一行自己会显示
            if now != last:
                progress(now)
                last = now
        time.sleep(poll)
    return "timeout", log.stage()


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


def crash_report(project: str, since: float, wait: float = 20.0) -> Optional[dict]:
    """工程 Saved/Crashes 里 since 之后的崩溃报告：{dir, error, callstack(前 12 帧)}；没有时 None。
    崩溃报告是崩溃后几秒才写完的，最多等 wait 秒。"""
    import re
    import time
    root = Path(project).parent / "Saved" / "Crashes"
    deadline = time.time() + wait
    while True:
        try:
            dirs = sorted((d for d in root.iterdir() if d.is_dir() and d.stat().st_mtime >= since - 2),
                          key=lambda d: d.stat().st_mtime, reverse=True)
        except OSError:
            dirs = []
        ctx_file = dirs[0] / "CrashContext.runtime-xml" if dirs else None
        if ctx_file is not None and ctx_file.is_file():
            text = ctx_file.read_text(encoding="utf-8", errors="replace")
            err = re.search(r"<ErrorMessage>(.*?)</ErrorMessage>", text, re.S)
            stack = re.search(r"<CallStack>(.*?)</CallStack>", text, re.S)
            frames = [ln.strip() for ln in (stack.group(1) if stack else "").splitlines() if ln.strip()]
            named = [f for f in frames if "!" in f] or frames          # 有符号的帧（模块!函数 [文件:行]）
            return {"dir": str(dirs[0]), "error": (err.group(1).strip() if err else "")[:500], "callstack": named[:12]}
        if time.time() > deadline:
            return {"dir": str(dirs[0])} if dirs else None
        time.sleep(1)

