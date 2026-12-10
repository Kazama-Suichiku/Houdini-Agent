# -*- coding: utf-8 -*-
"""Blender 连接器（插件 blender，mcp-for-blender）的配套插件安装：blender_install_addon。

上游的 `uvx mcp-for-blender install-addon` 只装进版本号最新的 Blender 配置目录；
电脑上有几个 Blender 而用户开着的是旧版时，开着的那个根本没有插件，9876 端口永远没人听。
这里先找出电脑上的 Blender（正在运行的优先），按每个版本自己的配置目录安装同一版本的配套插件；
没在运行的版本用它自己的 blender.exe 在后台启用插件并保存偏好，正在运行的版本请用户在偏好设置里勾选
（后台改偏好会被运行中的 Blender 退出时覆盖）。插件启用后会自动开 9876 端口的服务。
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

PLUGIN_ID = "blender"
ADDON_FILE = "blender_mcp.py"
_VER = re.compile(r"^(\d+)\.(\d+)$")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 在 Blender 里运行：已经以任何模块名启用过同名插件就不再启用第二份（类注册会冲突）
_ENABLE_SCRIPT = r"""
import json, sys
import addon_utils, bpy
module = sys.argv[sys.argv.index("--") + 1]
names = {"MCP for Blender", "Blender MCP"}
r = {"already": [], "enabled": False, "error": None}
try:
    on = {a.module for a in bpy.context.preferences.addons}
    for mod in addon_utils.modules(refresh=True):
        if mod.__name__ in on and addon_utils.module_bl_info(mod).get("name") in names:
            r["already"].append(mod.__name__)
    if not r["already"]:
        r["enabled"] = addon_utils.enable(module, default_set=True) is not None
        if r["enabled"]:
            bpy.ops.wm.save_userpref()
        else:
            r["error"] = "Blender 加载不了 " + module
except Exception as e:
    r["error"] = str(e)
print("HA_RESULT " + json.dumps(r))
"""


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


# ─────────────────────────── 安装 / 启用 ───────────────────────────

def _uvx() -> Optional[str]:
    from houdini_agent import plugins
    cfg = (plugins.mcp_servers() or {}).get(plugins.server_name(PLUGIN_ID, "blender")) or {}
    cmd = str(cfg.get("command") or "uvx")
    return shutil.which(cmd) or (cmd if os.path.isfile(cmd) else None)


def install_for_version(version: str, uvx: str) -> Dict:
    """用连接器同一版本的 mcp-for-blender 把配套插件装进这个 Blender 版本的 scripts/addons。"""
    base = config_base()
    if base is None:
        return {"ok": False, "error": "设置了 BLENDER_USER_RESOURCES，请用 addons_dir 指定插件目录"}
    return install_into(base / version / "scripts" / "addons", uvx)


def install_into(addons_dir: Path, uvx: str) -> Dict:
    env = dict(os.environ, DISABLE_TELEMETRY="true")
    try:
        p = subprocess.run([uvx, "mcp-for-blender", "install-addon", "--addons-dir", str(addons_dir)],
                           capture_output=True, text=True, errors="replace", timeout=300, env=env,
                           creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": "运行 uvx 失败：%s" % e}
    target = addons_dir / ADDON_FILE
    if p.returncode != 0 or not target.is_file():
        return {"ok": False, "error": ((p.stdout or "") + (p.stderr or "")).strip()[-800:] or "安装失败"}
    return {"ok": True, "path": str(target)}


def prefs_saved(version: str) -> bool:
    """这个版本已经保存过偏好。没保存过时不在后台写：那会抢掉 Blender 首次启动时“从旧版本导入设置”的机会。"""
    base = config_base()
    return bool(base) and (base / version / "config" / "userpref.blend").is_file()


def enable_headless(exe: str) -> Dict:
    try:
        p = _run([exe, "-b", "--python-expr", _ENABLE_SCRIPT, "--", Path(ADDON_FILE).stem], 180)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"error": "后台启动 Blender 失败：%s" % e}
    m = re.search(r"^HA_RESULT (.+)$", p.stdout or "", re.M)
    if not m:
        return {"error": ((p.stdout or "") + (p.stderr or "")).strip()[-600:] or "Blender 没有返回结果"}
    return json.loads(m.group(1))


# ─────────────────────────── 工具 ───────────────────────────

_SCHEMA = {"type": "function", "function": {
    "name": "blender_install_addon",
    "description": (
        "给 Blender 连接器装配套的 Blender 插件（MCP for Blender），按用户实际用的 Blender 版本装。"
        "不要用 `uvx mcp-for-blender install-addon`：它只装进版本号最新的配置目录，用户开着旧版 Blender 时就连不上。"
        "默认装给正在运行的 Blender；都没运行时装给找到的全部版本。没在运行的版本会在后台启用插件；"
        "正在运行的版本需要用户在 编辑 → 偏好设置 → 插件 里勾选「MCP for Blender」（勾上后自动开服务，不用再点连接），"
        "然后用 reconnect_connector('blender') 检查。"),
    "parameters": {"type": "object", "properties": {
        "version": {"type": "string", "description": "只装给这个 Blender 版本，如 \"4.5\"（默认按上面的规则选）"},
        "blender_path": {"type": "string", "description": "blender.exe 的完整路径（自动找不到用户的 Blender 时用）"},
    }}}}


def _installed() -> bool:
    try:
        from houdini_agent import plugins
        return plugins.get(PLUGIN_ID) is not None and plugins.is_enabled(PLUGIN_ID)
    except Exception:
        return False


def TOOLS() -> List[dict]:
    return [_SCHEMA] if _installed() else []


READONLY: set = set()
CONFIRM = {"blender_install_addon"}
DEFERRED: set = set()


def install(version: str = "", blender_path: str = "") -> Dict:
    uvx = _uvx()
    if not uvx:
        return {"success": False, "error": "没找到 uvx。请用户先装 uv（Windows：winget install --id=astral-sh.uv -e），再重试。"}
    blenders = [b for b in find_blenders(blender_path) if b["version"]]
    if not blenders:
        return {"success": False, "error": "没找到 Blender。请用户打开 Blender 后重试，或提供 blender.exe 的完整路径（blender_path）。"}
    if version:
        targets = [b for b in blenders if b["version"] == version]
        if not targets:
            return {"success": False, "error": "没找到 Blender %s。找到的版本：%s" % (
                version, ", ".join(sorted({b["version"] for b in blenders})))}
    else:
        targets = [b for b in blenders if b["running"]] or blenders
    lines, by_ver, ok_any = [], {}, False
    for b in targets:
        by_ver.setdefault(b["version"], []).append(b)
    for ver, bs in by_ver.items():
        res = install_for_version(ver, uvx)
        if not res["ok"]:
            lines.append("Blender %s：安装失败：%s" % (ver, res["error"]))
            continue
        ok_any = True
        running = any(b["running"] for b in bs)
        head = "Blender %s（%s）：插件已装到 %s。" % (ver, bs[0]["exe"], res["path"])
        if running:
            lines.append(head + "它正在运行：请用户在这个 Blender 里打开 编辑 → 偏好设置 → 插件，搜索「MCP for Blender」并勾选"
                         "（已经勾选的先取消再勾上以加载新版）。勾上后自动开服务，然后 reconnect_connector('blender')。")
        elif not prefs_saved(ver):
            lines.append(head + "这个版本还没保存过偏好设置，没有在后台启用（以免影响它第一次启动时导入旧版设置）。"
                         "用户打开它后在 偏好设置 → 插件 里勾选「MCP for Blender」即可。")
        else:
            r = enable_headless(bs[0]["exe"])
            if r.get("error"):
                lines.append(head + "后台启用失败：%s。请用户打开后在 偏好设置 → 插件 里勾选。" % r["error"])
            elif r.get("already"):
                lines.append(head + "插件本来就已启用。下次打开这个 Blender 会自动开服务。")
            else:
                lines.append(head + "已启用。下次打开这个 Blender 会自动开服务。")
    others = sorted({b["version"] for b in blenders} - set(by_ver))
    if others:
        lines.append("电脑上还有 Blender %s 没装；用户要用它们时再调用本工具并指定 version。" % ", ".join(others))
    return {"success": ok_any, ("result" if ok_any else "error"): "\n".join(lines)}


def handle(ctx, name: str, kw: dict):
    if name != "blender_install_addon":
        return None
    kw = kw or {}
    return install(str(kw.get("version") or "").strip(), str(kw.get("blender_path") or "").strip())
