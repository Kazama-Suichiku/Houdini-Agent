# -*- coding: utf-8 -*-
"""UE 工程：最近打开的工程、引擎自带的工程模板、从模板新建工程（App 侧，不需要 UE 在运行）。

最近工程：每个引擎版本把最近打开的工程记在
    %LOCALAPPDATA%/UnrealEngine/<版本>/Saved/Config/WindowsEditor/EditorSettings.ini
    RecentlyOpenedProjectFiles=(ProjectName="D:/x/X.uproject",LastOpenTime=2026.12.02-17.07.52)

新建工程：照编辑器「新建工程」的做法复制模板——
    Templates/<TP_x>/（去掉 Media、TemplateDefs.ini 等）+ TemplateDefs.ini 里 SharedContentPacks 指向的
    Templates/TemplateResources/<High|Standard>/<包名>/Content（放进工程的 Content/<包名>/，即 /Game/<包名>），
    再改工程名与 EngineAssociation。
只支持纯蓝图模板（没有 Source 目录）；C++ 模板要编译，不在这里做。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

_RECENT_RX = re.compile(r'RecentlyOpenedProjectFiles=\(ProjectName="([^"]+)",LastOpenTime=([\d.\-]+)\)')
_NAME_RX = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,19}$")
_ALWAYS_SKIP_DIRS = {"Binaries", "Build", "Intermediate", "Saved", "Media", "DerivedDataCache"}
_ALWAYS_SKIP_FILES = {"TemplateDefs.ini", "config.ini"}       # 模板说明与功能包清单，不属于新工程


def _ue_user_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "UnrealEngine"


def _engine_assoc(uproject: Path) -> str:
    try:
        return str(json.loads(uproject.read_text(encoding="utf-8-sig")).get("EngineAssociation") or "")
    except Exception:
        return ""


def recent_projects(limit: int = 15) -> List[Dict]:
    """各引擎版本记录的最近工程，合并去重、按最后打开时间倒序；已经不存在的工程不列。"""
    best: Dict[str, Dict] = {}
    base = _ue_user_dir()
    for ini in base.glob("*/Saved/Config/WindowsEditor/EditorSettings.ini") if base.is_dir() else []:
        try:
            text = ini.read_text(encoding="utf-8-sig", errors="replace")
        except Exception:
            continue
        for path, stamp in _RECENT_RX.findall(text):
            p = Path(path)
            key = os.path.normcase(os.path.normpath(str(p)))
            try:
                t = datetime.strptime(stamp, "%Y.%m.%d-%H.%M.%S")
            except ValueError:
                continue
            if key not in best or t > best[key]["_t"]:
                best[key] = {"_t": t, "path": str(p), "opened_with": ini.parents[3].name}
    out = []
    for rec in sorted(best.values(), key=lambda r: r["_t"], reverse=True):
        p = Path(rec["path"])
        if not p.is_file():
            continue
        out.append({"name": p.stem, "path": str(p), "engine": _engine_assoc(p) or rec["opened_with"],
                    "last_opened": rec["_t"].strftime("%Y-%m-%d %H:%M")})
        if len(out) >= limit:
            break
    return out


# ─────────────────────────── 模板 ───────────────────────────

def _defs(tpl: Path) -> str:
    f = tpl / "Config" / "TemplateDefs.ini"
    try:
        return f.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return ""


def _active_lines(text: str, key: str) -> List[str]:
    return [ln.split("=", 1)[1].strip() for ln in text.splitlines() if ln.strip().startswith(key + "=")]


def _localized(text: str, key: str, lang: str) -> str:
    for v in _active_lines(text, key):
        m = re.search(r'Language="([^"]+)",\s*Text="([^"]*)"', v)
        if m and m.group(1) == lang:
            return m.group(2)
    return ""


def _packs(spec: str) -> List[tuple]:
    """'(MountName="X",DetailLevels=("High"))' 或变体里的 '((DetailLevels=(Standard),MountName="X"))' → [(X, [High])]。"""
    out = []
    for m in re.finditer(r'\(([^()]*(?:\([^()]*\)[^()]*)*)\)', spec):
        body = m.group(1)
        name = re.search(r'MountName="([^"]+)"', body)
        if name:
            levels = re.findall(r'"?(High|Standard|Low)"?', body.split("DetailLevels", 1)[-1]) if "DetailLevels" in body else []
            out.append((name.group(1), levels or ["High", "Standard"]))
    return out


def templates(engine_path: str) -> List[Dict]:
    """引擎自带的纯蓝图工程模板：名字、显示名、说明、变体。"""
    root = Path(engine_path) / "Templates"
    out = []
    for d in sorted(root.glob("TP_*")) if root.is_dir() else []:
        if not (d / ("%s.uproject" % d.name)).is_file() or (d / "Source").exists():
            continue
        text = _defs(d)
        if re.search(r"^\s*bAllowProjectCreation\s*=\s*false", text, re.M | re.I):
            continue
        desc = _localized(text, "LocalizedDescriptions", "zh-Hans") or _localized(text, "LocalizedDescriptions", "en")
        out.append({"template": d.name,
                    "name": _localized(text, "LocalizedDisplayNames", "zh-Hans") or _localized(text, "LocalizedDisplayNames", "en") or d.name,
                    "description": re.split(r"(?<=[。.!！])\s*", desc)[0][:120],
                    "variants": [re.search(r'Name="([^"]+)"', v).group(1) for v in _active_lines(text, "Variants")
                                 if re.search(r'Name="([^"]+)"', v)]})
    return out


def _resource_dir(engine_root: Path, mount: str, levels: List[str]) -> Optional[Path]:
    base = engine_root / "Templates" / "TemplateResources"
    for lv in list(levels) + ["High", "Standard"]:
        d = base / lv / mount / "Content"
        if d.is_dir():
            return d
    return None


def create_project(name: str, location: str, engine: Dict, template: str = "TP_BlankBP", variant: str = "") -> Path:
    """从纯蓝图模板新建工程，返回 .uproject 路径。目标目录 <location>/<name> 必须不存在或为空。"""
    if not _NAME_RX.match(name or ""):
        raise ValueError("工程名只能用字母、数字、下划线，以字母开头，最多 20 个字符：%r" % name)
    engine_root = Path(engine["path"])
    tpl = engine_root / "Templates" / template
    if not (tpl / ("%s.uproject" % template)).is_file():
        raise FileNotFoundError("UE %s 里没有模板 %s（可用模板见 ue_setup action=list_templates）" % (engine["version"], template))
    if (tpl / "Source").exists():
        raise ValueError("%s 是 C++ 模板，需要编译，这里只支持纯蓝图模板（名字以 BP 结尾的那些）" % template)
    dest = Path(location).expanduser() / name
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError("目标目录已存在且不为空：%s" % dest)
    text = _defs(tpl)
    skip_dirs = _ALWAYS_SKIP_DIRS | set(_active_lines(text, "FoldersToIgnore"))
    skip_files = _ALWAYS_SKIP_FILES | {f.strip('"').replace("%TEMPLATENAME%", template)
                                       for f in _active_lines(text, "FilesToIgnore")}

    def ignore(dirpath, names):
        rel_root = Path(dirpath) == tpl
        return [n for n in names if (rel_root and n in skip_dirs) or n in skip_files]
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(tpl, dest, ignore=ignore, dirs_exist_ok=True)

    packs = [p for spec in _active_lines(text, "SharedContentPacks") for p in _packs("(" + spec + ")")]
    if variant:
        line = next((v for v in _active_lines(text, "Variants") if 'Name="%s"' % variant in v), None)
        if line is None:
            shutil.rmtree(dest, ignore_errors=True)
            raise ValueError("模板 %s 没有变体 %s" % (template, variant))
        packs += _packs(line.split("SharedContentPacks=", 1)[1]) if "SharedContentPacks=" in line else []
    missing = []
    for mount, levels in packs:
        src = _resource_dir(engine_root, mount, levels)
        if src is None:
            missing.append(mount)
            continue
        shutil.copytree(src, dest / "Content" / mount, dirs_exist_ok=True)     # 包挂在 /Game/<包名>/ 下

    proj = json.loads((tpl / ("%s.uproject" % template)).read_text(encoding="utf-8-sig"))
    proj["EngineAssociation"] = engine["key"] if engine.get("source") != "launcher" else engine["version"]
    uproject = dest / ("%s.uproject" % name)
    uproject.write_bytes(json.dumps(proj, indent="\t", ensure_ascii=False).replace("\n", "\r\n").encode("utf-8"))

    for ini in (dest / "Config").glob("*.ini"):
        body = ini.read_text(encoding="utf-8-sig", errors="replace")
        new = body.replace(template, name)
        new = re.sub(r"(?m)^ProjectID=[0-9A-Fa-f]{32}\s*$", "ProjectID=%s" % uuid.uuid4().hex.upper(), new)
        if new != body:
            ini.write_text(new, encoding="utf-8")
    if missing:
        raise RuntimeError("工程已建好（%s），但缺少模板内容包：%s" % (uproject, ", ".join(missing)))
    return uproject
