# -*- coding: utf-8 -*-
"""hagent update：认出自己是怎么装的，用同一种方式升级到最新版。

版本号来自官网 latest.json（与桌面版检查更新同源，见 utils.updater.check_update）。
能增量的地方先增量：新版本的运行时（hagent.exe / 独立 Python / 第三方依赖）和本机一样时，
只下几 MB 的补丁包（见 utils.cli_patch），否则才下完整包。

各安装方式的升级做法：
  script    一行命令安装的独立目录：补丁暂存到 _update_staged，马上换上（换不了就下次启动时换）；
            运行时变了：Windows 开一个新窗口等 hagent 退出后重跑 install.ps1，Linux 直接重跑 install.sh
  npm       新版启动器（HAGENT_LAUNCHER=2）：在启动器的缓存里装好新版本（补丁或完整包），下次启动就用它，
            不用等 npm 上发布新版本；旧版启动器只能 npm install -g houdini-agent@<npm 上的最新版本>
  scoop     新窗口里等 hagent 退出后 scoop update hagent
  desktop   桌面版安装目录里的 hagent.exe：用桌面版的更新器下载并在退出后替换；桌面版开着时请在桌面版里更新
  source    源码运行：git pull
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from houdini_agent.utils import cli_patch

INSTALL_PS1 = "https://houdini-agent.com/install.ps1"
INSTALL_SH = "https://houdini-agent.com/install.sh"
_ROOT = Path(__file__).resolve().parents[2]      # 源码 = 仓库根；Linux 独立包 = <安装目录>/_internal


def download_base() -> str:
    """与 packaging/npm/bin/hagent.js 的 BASE 一致。"""
    return (os.environ.get("HAGENT_DOWNLOAD_BASE") or "https://houdini-agent.com/download").rstrip("/")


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


def _fmt_mb(n) -> str:
    return "%.1f MB" % (int(n) / 1048576.0)


# ------------------------------------------------------------------ 下载

def _get(url, stream=False, timeout=30):
    from houdini_agent.utils import updater
    r = updater._requests().get(url, stream=stream, timeout=timeout, headers={"User-Agent": "hagent-update"})
    r.raise_for_status()
    return r


def fetch_info(version: str, plat: str):
    """新版本的补丁说明（HoudiniAgent-CLI-<版本>-<平台>.json）；没有或不完整时 None。"""
    try:
        d = _get("%s/%s" % (download_base(), cli_patch.info_name(version, plat)), timeout=15).json()
    except Exception:
        return None
    p = d.get("patch") if isinstance(d, dict) else None
    if not (isinstance(p, dict) and d.get("version") == version and d.get("runtime_hash")
            and isinstance(d.get("items"), list) and p.get("name") and p.get("sha256")):
        return None
    return d


def fetch_sha256(name: str) -> str:
    txt = _get("%s/%s.sha256" % (download_base(), name), timeout=15).text.strip()
    h = txt.split()[0].lower() if txt else ""
    if len(h) != 64:
        raise ValueError("%s.sha256 格式不对" % name)
    return h


def download(name: str, dest: Path, sha256: str, out) -> None:
    """下载 <base>/<name> 到 dest 并核对 sha256，每 10% 报一次进度。"""
    r = _get("%s/%s" % (download_base(), name), stream=True, timeout=60)
    total = int(r.headers.get("content-length") or 0)
    h, got, last = hashlib.sha256(), 0, -10
    with open(dest, "wb") as f:
        for chunk in r.iter_content(1 << 16):
            if not chunk:
                continue
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if total:
                pct = got * 100 // total
                if pct >= last + 10:
                    last = pct - pct % 10
                    out("  下载 %d%%（%s / %s）" % (last, _fmt_mb(got), _fmt_mb(total)))
    if h.hexdigest() != sha256.lower():
        dest.unlink(missing_ok=True)
        raise ValueError("%s 校验失败，下载的文件不完整或被改动过" % name)


def can_patch(where: Path, info) -> bool:
    local = cli_patch.local_runtime_hash(str(where))
    return bool(info and local and local == info["runtime_hash"])


# ------------------------------------------------------------------ 各安装方式

def _update_script(where: Path, new: str, info, out, apply_now: bool) -> int:
    if can_patch(where, info):
        with tempfile.TemporaryDirectory(prefix="hagent-update-") as tmp:
            archive = Path(tmp) / info["patch"]["name"]
            out("运行时没有变化，只下载增量补丁（%s）……" % _fmt_mb(info["patch"]["size"]))
            try:
                download(info["patch"]["name"], archive, info["patch"]["sha256"], out)
                cli_patch.stage(str(where), str(archive), info)
            except Exception as e:
                out("增量补丁没装上（%s），改为完整更新。" % e)
            else:
                if apply_now:
                    ver, err = cli_patch.apply_staged(str(where))
                    if ver:
                        out("已更新到 %s。" % ver)
                        return 0
                    if err:
                        out("暂时换不上（%s），可能有别的 hagent 窗口开着。" % err)
                out("新版本 %s 已下载，下次启动 hagent 时自动换上。" % new)
                return 0
    else:
        out("新版本换了运行时，需要下载完整包。")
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


def _npm_cache_install(where: Path, new: str, info, out) -> int:
    """新版启动器：在缓存里装好 <缓存>/<新版本>，启动器下次启动时选版本号最大的那份。"""
    cache = where.parent
    dest = cache / new
    if (dest / ".hagent-ready").is_file():
        out("新版本 %s 已经下载好了，下次运行 hagent 时启动。" % new)
        return 0
    plat = cli_patch.platform_key()
    work = Path(tempfile.mkdtemp(prefix=".tmp-", dir=str(cache)))
    try:
        pkg = work / "pkg"
        done = False
        if can_patch(where, info):
            out("运行时没有变化，只下载增量补丁（%s）……" % _fmt_mb(info["patch"]["size"]))
            try:
                archive = work / info["patch"]["name"]
                download(info["patch"]["name"], archive, info["patch"]["sha256"], out)
                shutil.copytree(where, pkg, ignore=shutil.ignore_patterns(".hagent-ready", cli_patch.STAGE))
                cli_patch.extract(str(archive), str(work / "p"))
                cli_patch.replace_layer(str(pkg), str(work / "p"), info["items"])
                done = cli_patch.read_version(str(pkg)) == new
                if not done:
                    out("补丁装完版本号不对，改为下载完整包。")
            except Exception as e:
                out("增量补丁没装上（%s），改为下载完整包。" % e)
        if not done:
            shutil.rmtree(pkg, ignore_errors=True)
            name = cli_patch.full_name(new, plat)
            archive = work / name
            out("下载完整包 %s ……" % name)
            download(name, archive, fetch_sha256(name), out)
            cli_patch.extract(str(archive), str(work / "x"))
            top = work / "x" / ("hagent" if plat == "win64" else "HoudiniAgent-CLI")
            if cli_patch.read_version(str(top)) != new:
                raise ValueError("完整包的版本号不对")
            os.replace(top, pkg)
        (pkg / ".hagent-ready").write_text(new + "\n", encoding="utf-8")
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        os.replace(pkg, dest)
    except Exception as e:
        out("更新失败：%s" % e)
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out("已更新到 %s，下次运行 hagent 时启动新版本。" % new)
    return 0


def _npm_registry_version(npm) -> str:
    try:
        r = subprocess.run([npm, "view", "houdini-agent", "version"], capture_output=True, text=True, timeout=60)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _update_npm_package(new: str, local: str, out) -> int:
    """旧版启动器只认 npm 包的版本：装 npm 上的最新版本（它可能比官网的晚几天）。"""
    from houdini_agent.utils import updater
    npm = shutil.which("npm")
    if not npm:
        out("这个 hagent 是用 npm 装的，但找不到 npm。请运行：npm install -g houdini-agent@latest")
        return 1
    reg = _npm_registry_version(npm)
    if not reg:
        out("查不到 npm 上的 houdini-agent 版本。请稍后再试，或运行：npm install -g houdini-agent@latest")
        return 1
    if not updater._version_gt(reg, local):
        out("npm 上的 houdini-agent 还是 %s，%s 还没发布到 npm。稍后再运行 hagent update，"
            "或改用一行命令安装：irm %s | iex" % (reg, new, INSTALL_PS1 if sys.platform == "win32" else INSTALL_SH))
        return 1
    out("运行 npm install -g houdini-agent@%s ……" % reg)
    code = subprocess.call([npm, "install", "-g", "houdini-agent@%s" % reg])
    if code != 0:
        out("npm 安装失败（退出码 %d）。用 bun / pnpm 装的请改用它们安装 houdini-agent@%s。" % (code, reg))
        return code
    out("已更新到 %s，下次运行 hagent 时会下载并启动新版本。以后 hagent update 会直接增量更新，不用再等 npm。" % reg)
    return 0


def run(out=print, apply_now=True) -> int:
    """apply_now：增量补丁下载后马上换上（hagent update 子命令）；交互界面里的 /update 传 False，下次启动再换。"""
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

    if channel == "npm" and os.environ.get("HAGENT_LAUNCHER") != "2":
        return _update_npm_package(new, local, out)
    if channel in ("script", "npm"):
        info = fetch_info(new, cli_patch.platform_key())
        if channel == "script":
            return _update_script(where, new, info, out, apply_now)
        return _npm_cache_install(where, new, info, out)

    if channel == "scoop":
        if sys.platform != "win32" or not shutil.which("scoop"):
            out("这个 hagent 是用 Scoop 装的，请运行：scoop update hagent")
            return 1
        _after_exit_window("hagent 更新", "scoop update hagent; if ($LASTEXITCODE) { throw 'scoop 退出码 ' + $LASTEXITCODE }")
        out("已在新窗口里准备好更新（scoop update hagent），hagent 退出后自动开始。")
        return 0

    # desktop：hagent.exe 和桌面版在同一个目录，整个目录一起换（桌面版的更新器自己会用增量补丁）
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
