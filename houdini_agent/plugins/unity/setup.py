# -*- coding: utf-8 -*-
"""App 侧：找 Unity 编辑器和工程、把 Houdini Agent Bridge 包装进工程、启动 Unity、新建工程。

Unity 没有 UE_PYTHONPATH 那样的全局加载点：编辑器代码必须在工程里。Bridge 是一个 Editor-only 的 UPM 包，
原样复制到 <工程>/Packages/com.houdiniagent.unity（嵌入式包，随工程走，队友拉下来也能编译）；
它只在本机有 Houdini Agent 数据目录时才开端口。.meta 按包内相对路径算出固定 GUID，
每台机器、每次更新都一样，不会在版本库里来回变。
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

PACKAGE = "com.houdiniagent.unity"
BRIDGE_REV = 1                      # 与 Editor/Bridge.cs 的 Rev 一致；包的行为改了就一起 +1
MIN_VERSION = (2022, 3)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_VER_RE = re.compile(r"(\d{4}\.\d+\.\d+[abfpx]\d+(?:c\d+)?)")


def package_source() -> Path:
    return Path(__file__).resolve().parent / "unity_package" / PACKAGE


def parse_version(v: str) -> tuple:
    """"2022.3.62f2c1" → (2022, 3, 62)。"""
    m = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", v or "")
    return tuple(int(x) for x in m.groups() if x is not None) if m else ()


def supported(v: str) -> bool:
    return parse_version(v)[:2] >= MIN_VERSION


# ─────────────────────────── Unity Hub ───────────────────────────

def hub_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "UnityHub"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "UnityHub"
    return Path.home() / ".config" / "UnityHub"


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def editor_log() -> Path:
    """Unity 默认的编辑器日志（Agent 启动的编辑器另写到工程 Logs/HoudiniAgent-Editor.log）。"""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Unity" / "Editor" / "Editor.log"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "Unity" / "Editor.log"
    return Path.home() / ".config" / "unity3d" / "Editor.log"


def project_log(project: str) -> Path:
    return Path(project) / "Logs" / "HoudiniAgent-Editor.log"


# ─────────────────────────── 编辑器安装 ───────────────────────────

def _exe_in(version_dir: Path) -> Optional[Path]:
    for rel in (("Editor", "Unity.exe"), ("Unity.app", "Contents", "MacOS", "Unity"), ("Editor", "Unity")):
        p = version_dir.joinpath(*rel)
        if p.is_file():
            return p
    return None


def find_editors() -> List[Dict]:
    """已安装的 Unity 编辑器 [{version, editor, source}]，新版本在前。
    来源：Hub 默认目录、Hub 里设的安装位置（secondaryInstallPath.json）、Hub 手动添加的（editors-v2.json）、
    不经 Hub 安装的独立版本（Program Files\\Unity 2022.3.x）。"""
    roots: List[Path] = []
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        roots.append(Path(pf) / "Unity" / "Hub" / "Editor")
    elif sys.platform == "darwin":
        roots.append(Path("/Applications/Unity/Hub/Editor"))
    else:
        roots.append(Path.home() / "Unity" / "Hub" / "Editor")
    sec = _read_json(hub_dir() / "secondaryInstallPath.json")
    if isinstance(sec, str) and sec.strip():
        roots.append(Path(sec.strip()))
    found: Dict[str, Dict] = {}

    def add(exe: Path, version: str, source: str):
        key = os.path.normcase(str(exe))
        if version and key not in {os.path.normcase(e["editor"]) for e in found.values()}:
            found.setdefault(version + "|" + key, {"version": version, "editor": str(exe), "source": source})

    for root in roots:
        try:
            dirs = [d for d in root.iterdir() if d.is_dir()]
        except OSError:
            continue
        for d in dirs:
            exe = _exe_in(d)
            if exe and _VER_RE.match(d.name):
                add(exe, d.name, "hub")
    manual = _read_json(hub_dir() / "editors-v2.json")
    if isinstance(manual, dict):
        for item in (manual.get("data") or []):
            loc = (item or {}).get("location")
            loc = loc[0] if isinstance(loc, list) and loc else loc
            ver = str((item or {}).get("version") or "")
            if loc and Path(loc).is_file():
                add(Path(loc), ver or (_VER_RE.search(loc) or [""])[0], "hub")
    if sys.platform == "win32":
        for pf in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")}:
            if not pf:
                continue
            for exe in glob.glob(os.path.join(pf, "Unity*", "Editor", "Unity.exe")):
                m = _VER_RE.search(exe)
                if m:
                    add(Path(exe), m.group(1), "standalone")
    return sorted(found.values(), key=lambda e: parse_version(e["version"]) + (e["version"],), reverse=True)


def editor_for_version(version: str, editors: Optional[List[Dict]] = None) -> Optional[Dict]:
    editors = find_editors() if editors is None else editors
    return next((e for e in editors if e["version"] == version), None)


# ─────────────────────────── 工程 ───────────────────────────

def project_version(project: str) -> str:
    try:
        text = (Path(project) / "ProjectSettings" / "ProjectVersion.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    m = re.search(r"m_EditorVersion:\s*(\S+)", text)
    return m.group(1) if m else ""


def is_project(path: str) -> bool:
    p = Path(path)
    return (p / "Assets").is_dir() and (p / "ProjectSettings").is_dir()


def recent_projects(limit: int = 10) -> List[Dict]:
    """Unity Hub 里的工程（最近修改的在前）：[{path, name, version, last_opened, bridge}]。"""
    data = _read_json(hub_dir() / "projects-v1.json")
    items = list(((data or {}).get("data") or {}).values()) if isinstance(data, dict) else []
    out = []
    for it in items:
        path = str((it or {}).get("path") or "")
        if not path or not is_project(path):
            continue
        ts = float(it.get("lastModified") or 0) / 1000.0
        out.append({"path": path, "name": it.get("title") or Path(path).name,
                    "version": project_version(path) or str(it.get("version") or ""),
                    "last_opened": time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "",
                    "bridge": installed_rev(path), "_ts": ts})
    out.sort(key=lambda x: x["_ts"], reverse=True)
    for x in out:
        x.pop("_ts")
    return out[:limit]


# ─────────────────────────── 安装 Bridge 包 ───────────────────────────

def package_dir(project: str) -> Path:
    return Path(project) / "Packages" / PACKAGE


def installed_rev(project: str) -> int:
    """工程里已装的 Bridge 版本；没装为 0。"""
    try:
        text = (package_dir(project) / "Editor" / "Bridge.cs").read_text(encoding="utf-8")
    except OSError:
        return 0
    m = re.search(r"public const int Rev = (\d+);", text)
    return int(m.group(1)) if m else 0


def _guid(rel: str) -> str:
    return hashlib.md5(("%s/%s" % (PACKAGE, rel)).encode("utf-8")).hexdigest()


_META_FOLDER = "fileFormatVersion: 2\nguid: {g}\nfolderAsset: yes\nDefaultImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n"
_META_CS = ("fileFormatVersion: 2\nguid: {g}\nMonoImporter:\n  externalObjects: {{}}\n  serializedVersion: 2\n  defaultReferences: []\n"
            "  executionOrder: 0\n  icon: {{instanceID: 0}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
_META_ASMDEF = "fileFormatVersion: 2\nguid: {g}\nAssemblyDefinitionImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n"
_META_MANIFEST = "fileFormatVersion: 2\nguid: {g}\nPackageManifestImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n"
_META_TEXT = "fileFormatVersion: 2\nguid: {g}\nTextScriptImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n"


def _meta_for(rel: str, is_dir: bool) -> str:
    if is_dir:
        tpl = _META_FOLDER
    elif rel.endswith(".cs"):
        tpl = _META_CS
    elif rel == "package.json":
        tpl = _META_MANIFEST
    elif rel.endswith(".asmdef"):
        tpl = _META_ASMDEF
    else:
        tpl = _META_TEXT
    return tpl.format(g=_guid(rel))


def install_package(project: str) -> Path:
    """把 Bridge 包复制进工程（整个目录替换），写好固定 GUID 的 .meta。返回包目录。"""
    if not is_project(project):
        raise FileNotFoundError("不是 Unity 工程（没有 Assets / ProjectSettings）：%s" % project)
    src, dest = package_source(), package_dir(project)
    tmp = dest.with_name(dest.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("*.meta", "__pycache__"))
    for root, dirs, files in os.walk(tmp):
        for name in dirs + files:
            full = Path(root) / name
            rel = full.relative_to(tmp).as_posix()
            full.with_name(name + ".meta").write_text(_meta_for(rel, full.is_dir()), encoding="utf-8", newline="\n")
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    return dest


# ─────────────────────────── 进程 ───────────────────────────

def running_editors() -> List[Dict]:
    """正在运行的 Unity 编辑器 [{pid, project}]（project 从命令行的 -projectPath 读，读不到为空）。"""
    out: List[Dict] = []
    try:
        if sys.platform == "win32":
            p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                "Get-CimInstance Win32_Process -Filter \"Name='Unity.exe'\" | "
                                "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
                               capture_output=True, timeout=30, creationflags=_NO_WINDOW)
            text = p.stdout.decode("utf-8", errors="replace")
        else:
            p = subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, timeout=15)
            text = "\n".join("%s\t%s" % tuple(l.strip().split(None, 1)) for l in p.stdout.decode("utf-8", "replace").splitlines()
                             if re.search(r"/Unity(\.app/Contents/MacOS/Unity)?\s", l + " ") and len(l.strip().split(None, 1)) == 2)
    except (OSError, subprocess.TimeoutExpired):
        return out
    for line in text.splitlines():
        pid, _, cmd = line.partition("\t")
        if not pid.strip().isdigit():
            continue
        m = re.search(r"-projectpath\s+(\"[^\"]+\"|\S+)", cmd, re.I)
        if m and "-batchmode" in cmd.lower():
            continue
        out.append({"pid": int(pid), "project": m.group(1).strip('"') if m else ""})
    return out


def launch(project: str, editor: Dict) -> subprocess.Popen:
    """用指定编辑器打开工程，日志写到工程的 Logs/HoudiniAgent-Editor.log（方便按工程看启动进度）。"""
    log = project_log(project)
    log.parent.mkdir(parents=True, exist_ok=True)
    args = [editor["editor"], "-projectPath", str(Path(project).resolve()), "-logFile", str(log)]
    return subprocess.Popen(args, cwd=str(Path(editor["editor"]).parent))


def templates(editor: Dict) -> List[Dict]:
    """编辑器自带的工程模板 [{id, file}]：3d（默认）、urp、hdrp 等。"""
    exe = Path(editor["editor"])
    base = exe.parent / "Data" if exe.suffix.lower() == ".exe" or exe.parent.name == "Editor" else exe.parent.parent
    pdir = None
    for cand in (base / "Resources" / "PackageManager" / "ProjectTemplates",
                 exe.parents[1] / "Resources" / "PackageManager" / "ProjectTemplates"):
        if cand.is_dir():
            pdir = cand
            break
    out = [{"id": "3d", "file": ""}]
    if pdir is None:
        return out
    names = {"universal": "urp", "hd": "hdrp", "3d": "3d-template", "2d": "2d"}
    for f in sorted(pdir.glob("com.unity.template.*.tgz")):
        stem = f.name[len("com.unity.template."):].rsplit("-", 1)[0]
        out.append({"id": names.get(stem, stem), "file": str(f)})
    return out


LICENSE_HINT = ("Unity 没有可用的许可证：请用户打开 Unity Hub 登录 Unity 账号（个人版免费），"
                "在 Hub 的 偏好设置 → 许可证 里确认有有效许可证，然后重试。")


def create_project(path: str, editor: Dict, template: str = "3d", timeout: float = 900) -> str:
    """用批处理模式新建工程（需要有效的 Unity 许可证）。返回工程路径。"""
    target = Path(path).resolve()
    if target.exists() and any(target.iterdir()):
        raise FileExistsError("目录已存在且不是空的：%s" % target)
    tpl = next((t for t in templates(editor) if t["id"] == template), None)
    if tpl is None:
        raise ValueError("没有模板 %s（可选：%s）" % (template, ", ".join(t["id"] for t in templates(editor))))
    log = target.parent / (target.name + "-create.log")
    target.parent.mkdir(parents=True, exist_ok=True)
    args = [editor["editor"], "-batchmode", "-quit", "-createProject", str(target), "-logFile", str(log)]
    if tpl["file"]:
        args += ["-cloneFromTemplate", tpl["file"]]
    p = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    if p.returncode != 0 or not is_project(str(target)):
        if "No valid Unity Editor license" in text:
            raise RuntimeError(LICENSE_HINT)
        tail = "\n".join(l for l in text.splitlines()[-30:] if l.strip())
        raise RuntimeError("Unity 新建工程失败（退出码 %s）。日志 %s 末尾：\n%s" % (p.returncode, log, tail[-1500:]))
    try:
        log.unlink()
    except OSError:
        pass
    return str(target)


# ─────────────────────────── 启动进度 ───────────────────────────

class StartupLog:
    """增量读编辑器日志，判断 Unity 启动到哪一步、有没有失败。"""

    STAGES = (
        ("[Licensing::", "正在验证 Unity 许可证"),
        ("Start importing", "正在导入资产（新工程或大工程第一次打开会比较久）"),
        ("Asset Pipeline Refresh", "正在刷新资产"),
        ("Begin MonoManager ReloadAssembly", "正在编译和加载脚本"),
        ("[Houdini Agent] Unity bridge listening", "Bridge 已启动，正在连接"),
    )
    FAILURES = (
        ("No valid Unity Editor license", LICENSE_HINT),
        ("Scripts have compiler errors", "工程脚本有编译错误，Unity 进了安全模式，Bridge 没有加载。请用户在 Unity 里修好错误（或退出安全模式）。"),
    )

    def __init__(self, path: Path):
        self.path, self.offset, self.seen, self.failure = path, 0, [], ""

    def poll(self) -> None:
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                chunk = f.read()
                self.offset = f.tell()
        except OSError:
            return
        text = chunk.decode("utf-8", errors="replace")
        for marker, label in self.STAGES:
            if marker in text and label not in self.seen:
                self.seen.append(label)
        for marker, why in self.FAILURES:
            if marker in text:
                self.failure = why

    def stage(self) -> str:
        return self.seen[-1] if self.seen else "正在启动 Unity"


def wait_for_bridge(project: str, timeout: float = 900.0, exclude_pids=(), proc=None, progress=None,
                    should_stop=None, poll: float = 2.0) -> tuple:
    """等打开指定工程的 Unity 连上 Bridge。返回 ("connected", ping) / ("failed", 原因) / ("stopped", "") / ("timeout", 阶段)。"""
    from houdini_agent.plugins.unity import client
    want = os.path.normcase(os.path.normpath(project))
    log = StartupLog(project_log(project))
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        for inst in client.discover():
            if inst.get("pid") in exclude_pids or inst.get("reloading"):
                continue
            if os.path.normcase(os.path.normpath(str(inst.get("project") or ""))) != want:
                continue
            client.select(inst["port"])
            return "connected", inst
        log.poll()
        if log.failure:
            return "failed", "%s（日志：%s）" % (log.failure, log.path)
        if proc is not None and proc.poll() is not None:
            return "failed", "Unity 进程退出了（退出码 %s），日志：%s" % (proc.returncode, log.path)
        if should_stop is not None and should_stop():
            return "stopped", ""
        if progress is not None and log.stage() != last:
            last = log.stage()
            progress(last)
        time.sleep(poll)
    return "timeout", log.stage()
