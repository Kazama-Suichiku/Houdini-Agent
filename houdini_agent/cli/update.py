# -*- coding: utf-8 -*-
"""hagent update：认出自己是怎么装的，用同一种方式升级到最新版。

版本号来自官网 latest.json（与桌面版检查更新同源，见 utils.updater.check_update）。
各安装方式的升级做法：
  npm       npm install -g houdini-agent@<新版本>（包装脚本下次启动时下载对应的 hagent）
  script    一行命令安装的独立目录：Windows 上运行中的 hagent.exe 锁着自己的文件，
            开一个新窗口等 hagent 退出后重跑 install.ps1；Linux 直接重跑 install.sh
  scoop     新窗口里等 hagent 退出后 scoop update hagent
  desktop   桌面版安装目录里的 hagent.exe：用桌面版的更新器下载并在退出后替换；桌面版开着时请在桌面版里更新
  source    源码运行：git pull
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

INSTALL_PS1 = "https://houdini-agent.com/install.ps1"
INSTALL_SH = "https://houdini-agent.com/install.sh"
_ROOT = Path(__file__).resolve().parents[2]      # 源码 = 仓库根；Linux 独立包 = <安装目录>/_internal


def _npm_cache_root() -> Path:
    """与 packaging/npm/bin/hagent.js 的 cacheRoot() 一致。"""
    if os.environ.get("HAGENT_NPM_CACHE"):
        return Path(os.environ["HAGENT_NPM_CACHE"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "hagent" / "npm"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "hagent" / "npm"


def _under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def detect(exe=None, frozen=None, root=None):
    """返回 (安装方式, 安装目录)。安装方式：npm / script / scoop / desktop / source。"""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if frozen:
        d = Path(exe or sys.executable).resolve().parent
    else:
        r = Path(root or _ROOT)
        if not (r.name == "_internal" and (r.parent / "python").is_dir()):
            return "source", r
        d = r.parent                                   # Linux 独立包
    if _under(d, _npm_cache_root()):
        return "npm", d
    parts = [p.lower() for p in d.parts]
    if "scoop" in parts and "apps" in parts:
        return "scoop", d
    if (d / "Houdini Agent.exe").exists():
        return "desktop", d
    return "script", d


def _desktop_running(app_dir: Path) -> bool:
    if sys.platform != "win32":
        return False
    target = str(app_dir / "Houdini Agent.exe").lower()
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-Process 'Houdini Agent' -ErrorAction SilentlyContinue | ForEach-Object { $_.Path }"],
                             capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return False
    return any(line.strip().lower() == target for line in out.splitlines())


def _after_exit_window(title: str, ps_command: str) -> None:
    """新开一个 PowerShell 窗口：等当前 hagent 退出（解除文件锁）后执行 ps_command，结束后等回车再关。"""
    script = (
        "$Host.UI.RawUI.WindowTitle = %s; "
        "Write-Host '等 hagent 退出后开始更新……'; "
        "try { Wait-Process -Id %d -ErrorAction Stop } catch {}; "
        "try { %s; Write-Host ''; Write-Host '更新完成。' -ForegroundColor Green } "
        "catch { Write-Host ''; Write-Host ('更新失败：' + $_) -ForegroundColor Red }; "
        "Read-Host '按回车关闭'"
    ) % (_ps_quote(title), os.getpid(), ps_command)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), close_fds=True)


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def run(out=print) -> int:
    from houdini_agent.utils import updater
    channel, where = detect()
    local = updater.get_local_version()
    if channel == "source":
        out("这是源码运行的 hagent（%s），用 git pull 更新。" % where)
        return 0
    out("当前版本 %s，正在检查新版本……" % local)
    r = updater.check_update(timeout=10.0)
    if r.get("error"):
        out("检查更新失败：%s" % r["error"])
        return 1
    new = r.get("remote_version") or ""
    if not r.get("has_update"):
        out("已是最新版本（%s）。" % local)
        return 0
    out("发现新版本 %s%s。" % (new, ("：" + r["release_notes"]) if r.get("release_notes") else ""))

    if channel == "npm":
        npm = shutil.which("npm")
        if not npm:
            out("这个 hagent 是用 npm 装的，但找不到 npm。请运行：npm install -g houdini-agent@latest")
            return 1
        out("运行 npm install -g houdini-agent@%s ……" % new)
        code = subprocess.call([npm, "install", "-g", "houdini-agent@%s" % new])
        if code != 0:
            out("npm 安装失败（退出码 %d）。用 bun / pnpm 装的请改用它们安装 houdini-agent@%s。" % (code, new))
            return code
        out("已更新到 %s，下次运行 hagent 时会下载并启动新版本。" % new)
        return 0

    if channel == "scoop":
        if sys.platform != "win32" or not shutil.which("scoop"):
            out("这个 hagent 是用 Scoop 装的，请运行：scoop update hagent")
            return 1
        _after_exit_window("hagent 更新", "scoop update hagent; if ($LASTEXITCODE) { throw 'scoop 退出码 ' + $LASTEXITCODE }")
        out("已在新窗口里准备好更新（scoop update hagent），hagent 退出后自动开始。")
        return 0

    if channel == "script":
        if sys.platform == "win32":
            cmd = "$env:HAGENT_INSTALL_DIR = %s; irm %s | iex" % (_ps_quote(str(where)), INSTALL_PS1)
            _after_exit_window("hagent 更新", cmd)
            out("已在新窗口里准备好更新（重新安装到 %s），hagent 退出后自动开始。" % where)
            return 0
        env = dict(os.environ, HAGENT_INSTALL_DIR=str(where))
        code = subprocess.call(["sh", "-c", "curl -fsSL %s | sh" % INSTALL_SH], env=env)
        if code != 0:
            out("更新失败（退出码 %d）。可以手动运行：curl -fsSL %s | sh" % (code, INSTALL_SH))
        return code

    # desktop：hagent.exe 和桌面版在同一个目录，整个目录一起换
    if _desktop_running(where):
        out("桌面版 Houdini Agent 正在运行，hagent 和它装在一起：请在桌面版里更新（帮助 › 检查更新），"
            "或者关掉桌面版后再运行 hagent update。")
        return 1
    last = [-1]

    def prog(pct):
        p = int(pct)
        if p // 10 != last[0] // 10:
            last[0] = p
            out("  下载 %d%%" % p)
    st = updater.stage_update(progress_callback=prog) or {}
    if not st.get("success") or not st.get("staged"):
        out("下载更新失败：%s" % (st.get("error") or "未知错误"))
        return 1
    res = updater.apply_staged_update(st["staged"], relaunch=False)
    if not res.get("started"):
        out("更新没有开始：%s" % res.get("error", ""))
        return 1
    out("新版本 %s 已下载，hagent 退出后自动替换（桌面版一起更新）。" % new)
    return 0
