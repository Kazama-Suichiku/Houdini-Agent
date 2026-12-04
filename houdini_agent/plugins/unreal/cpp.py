# -*- coding: utf-8 -*-
"""UE 工程的 C++（App 侧执行，不依赖 unreal）。

- 工程代码概况：模块、依赖、类、工具链、自上次编译以来改了什么、该走哪条编译路线
- 新建模块（纯蓝图工程第一次写 C++）/ 新建类（按父类生成正确的头文件、导出宏、include、Build.cs 依赖）
- 编译：只改了 .cpp → Live Coding 热补丁（编辑器里执行）；头文件、新增 / 删除文件、Build.cs、.uproject 变了
  → UnrealBuildTool 完整编译（编辑器要先关）。完整编译放进 Windows 作业对象，按可提交内存定并行数，内存吃紧时终止
- 编译错误解析成 文件 / 行 / 错误码 / 信息 / 源码片段 / 修法提示；内存安全静态检查
- 源码检查点：每次编译成功把 Source 存一份（工程 Saved/HoudiniAgent/cpp/snapshots），既是回滚点，也是判断改动的基准
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from houdini_agent.utils import sysmem

SOURCE_EXT = {".h", ".hpp", ".inl", ".cpp", ".c", ".cs"}
HEADER_EXT = {".h", ".hpp", ".inl"}
KEEP_SNAPSHOTS = 5
GB_PER_ACTION = 2.5            # 一个编译进程（cl.exe）最多约 1~3 GB
MIN_FREE_GB_TO_BUILD = 8
MIN_FREE_GB_WHILE_BUILDING = 5
MAX_ERRORS = 20
BUILD_TIMEOUT = 3600
_SKIP_DIRS = {"Intermediate", "Binaries", "Saved", "DerivedDataCache", ".vs", ".git"}
_OWN_PLUGINS = {"HoudiniAgentUE"}


# ─────────────────────────── 工程结构 ───────────────────────────

def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent="\t", ensure_ascii=False), encoding="utf-8")


def state_dir(project: str) -> Path:
    return Path(project).parent / "Saved" / "HoudiniAgent" / "cpp"


def _plugins(project: str) -> List[Tuple[str, Path]]:
    """工程插件里带代码的（名字, .uplugin），不含 Agent 自己的辅助插件。"""
    out = []
    root = Path(project).parent / "Plugins"
    if root.is_dir():
        for up in root.rglob("*.uplugin"):
            if up.stem not in _OWN_PLUGINS and not (set(up.relative_to(root).parts) & _SKIP_DIRS):
                out.append((up.stem, up))
    return out


_DEP_LIST = re.compile(r"(Public|Private)DependencyModuleNames\s*\.\s*AddRange\s*\(\s*new\s+string\s*\[\s*\]\s*\{([^}]*)\}", re.S)
_DEP_ONE = re.compile(r"(Public|Private)DependencyModuleNames\s*\.\s*Add\s*\(\s*\"(\w+)\"\s*\)")


def build_cs_deps(path: Path) -> Dict[str, List[str]]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return {"public": [], "private": []}
    deps = {"public": [], "private": []}
    for kind, body in _DEP_LIST.findall(text):
        deps[kind.lower()] += re.findall(r"\"(\w+)\"", body)
    for kind, name in _DEP_ONE.findall(text):
        deps[kind.lower()].append(name)
    return deps


def modules(project: str) -> List[dict]:
    """工程的代码模块：Source/ 下的（.uproject 里登记的）和工程插件里的。"""
    out = []
    proj = Path(project)
    for m in _read_json(proj).get("Modules") or []:
        d = proj.parent / "Source" / m.get("Name", "")
        out.append({"name": m.get("Name", ""), "dir": d, "type": m.get("Type", "Runtime"), "owner": "project"})
    for name, up in _plugins(project):
        for m in _read_json(up).get("Modules") or []:
            d = up.parent / "Source" / m.get("Name", "")
            out.append({"name": m.get("Name", ""), "dir": d, "type": m.get("Type", "Runtime"), "owner": "plugin:" + name})
    for m in out:
        m["build_cs"] = m["dir"] / ("%s.Build.cs" % m["name"])
        m["deps"] = build_cs_deps(m["build_cs"])
        m["split"] = (m["dir"] / "Public").is_dir() or (m["dir"] / "Private").is_dir()
    return out


def source_roots(project: str) -> List[Path]:
    roots = [Path(project).parent / "Source"]
    roots += [up.parent / "Source" for _n, up in _plugins(project)]
    return [r for r in roots if r.is_dir()]


def source_files(project: str) -> Dict[str, Path]:
    """工程里所有 C++ / C# 源文件：工程目录下的相对路径 → 绝对路径。"""
    base = Path(project).parent
    out = {}
    for root in source_roots(project):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            for f in filenames:
                if os.path.splitext(f)[1].lower() in SOURCE_EXT:
                    p = Path(dirpath) / f
                    out[p.relative_to(base).as_posix()] = p
    return out


_CLASS = re.compile(r"\b(UCLASS|USTRUCT|UINTERFACE|UENUM)\s*\([^)]*\)\s*(?:class|struct|enum(?:\s+class)?)\s+(?:\w+_API\s+)?(\w+)"
                    r"(?:\s+final)?(?:\s*:\s*(?:public\s+)?(\w+))?", re.S)


def project_types(project: str) -> List[dict]:
    """工程里的反射类型（UCLASS / USTRUCT / UENUM）：名字、父类、头文件、所在模块。"""
    out = []
    for m in modules(project):
        if not m["dir"].is_dir():
            continue
        for p in m["dir"].rglob("*.h"):
            try:
                text = p.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            for macro, name, parent in _CLASS.findall(text):
                out.append({"kind": macro, "name": name, "parent": parent, "module": m["name"], "header": str(p),
                            "include": _include_for(m, p)})
    return out


def _include_for(module: dict, header: Path) -> str:
    base = module["dir"] / "Public" if module["split"] and (module["dir"] / "Public") in header.parents else module["dir"]
    try:
        return header.relative_to(base).as_posix()
    except ValueError:
        return header.name


def editor_target(project: str) -> str:
    """编辑器目标名（Source/<X>.Target.cs 里 Type = TargetType.Editor 的那个）。"""
    src = Path(project).parent / "Source"
    for p in sorted(src.glob("*.Target.cs")):
        try:
            if "TargetType.Editor" in p.read_text(encoding="utf-8-sig"):
                return p.name[:-len(".Target.cs")]
        except OSError:
            pass
    return ""


def find_msvc() -> str:
    """装了 C++ 桌面开发组件的 Visual Studio / Build Tools 的目录；没有时空串。"""
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        return ""
    try:
        out = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                              "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                             capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return out.stdout.decode("utf-8", "replace").strip().splitlines()[0] if out.stdout.strip() else ""
    except Exception:
        return ""


# ─────────────────────────── 改动检测 / 编译路线 ───────────────────────────

def _sha1(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _state(project: str) -> dict:
    return _read_json(state_dir(project) / "state.json")


def _module_dlls(project: str) -> List[Path]:
    out = []
    for m in modules(project):
        bin_dir = (m["dir"].parent.parent if m["owner"] != "project" else Path(project).parent) / "Binaries" / "Win64"
        out += list(bin_dir.glob("UnrealEditor-%s*.dll" % m["name"]))
    return out


def changes(project: str) -> dict:
    """自上次编译成功以来的改动，和该走的编译路线。没有记录（Agent 还没编过）时按模块 DLL 的时间比较。"""
    files = source_files(project)
    st = _state(project)
    base = st.get("files")
    added, removed, modified = [], [], []
    if base is not None:
        cur = {rel: _sha1(p) for rel, p in files.items()}
        added = sorted(set(cur) - set(base))
        removed = sorted(set(base) - set(cur))
        modified = sorted(r for r in cur if r in base and cur[r] != base[r])
    else:
        dlls = _module_dlls(project)
        built = min((d.stat().st_mtime for d in dlls), default=0)
        modified = sorted(rel for rel, p in files.items() if p.stat().st_mtime > built) if built else []
        if not built and files:
            added = sorted(files)
    reasons = []
    mods = modules(project)
    if not mods:
        reasons.append("工程还没有 C++ 模块")
    if not _module_dlls(project) and files:
        reasons.append("模块还没编译过")
    if added or removed:
        reasons.append("新增或删除了源文件")
    hdr = [r for r in modified if os.path.splitext(r)[1].lower() in HEADER_EXT]
    if hdr:
        reasons.append("改了头文件（%s）：类的结构 / 反射信息可能变了，Live Coding 处理不了" % "、".join(hdr[:5]))
    cs = [r for r in modified if r.endswith(".cs")]
    if cs:
        reasons.append("改了 Build.cs / Target.cs")
    uproject_mods = [m.get("Name", "") for m in _read_json(Path(project)).get("Modules") or []]
    if base is not None and sorted(st.get("modules") or []) != sorted(uproject_mods):
        reasons.append(".uproject 里的模块变了")
    return {"added": added, "removed": removed, "modified": modified,
            "route": "full" if reasons else ("live" if (added or removed or modified) else "none"),
            "full_reasons": reasons, "live_patches_not_on_disk": bool(st.get("live_pending"))}


def record_build(project: str, how: str, label: str) -> str:
    """编译成功：记下源码基准，存一份源码检查点。返回检查点 id。"""
    files = source_files(project)
    st = _state(project)
    st["files"] = {rel: _sha1(p) for rel, p in files.items()}
    st["modules"] = [m.get("Name", "") for m in _read_json(Path(project)).get("Modules") or []]
    st["live_pending"] = how == "live"          # Live Coding 的补丁只在编辑器内存里，磁盘上的 DLL 还是旧的
    st["built_at"] = time.time()
    _write_json(state_dir(project) / "state.json", st)
    return save_snapshot(project, label)


# ─────────────────────────── 源码检查点 ───────────────────────────

def _snap_root(project: str) -> Path:
    return state_dir(project) / "snapshots"


def list_snapshots(project: str) -> List[dict]:
    root = _snap_root(project)
    items = [_read_json(d / "manifest.json") for d in root.iterdir() if d.is_dir()] if root.is_dir() else []
    return sorted([i for i in items if i.get("id")], key=lambda i: i["time"], reverse=True)


def save_snapshot(project: str, label: str, protect: str = "") -> str:
    """存一份工程源码；只留最近 KEEP_SNAPSHOTS 份（protect 这份不删：正要恢复的检查点）。"""
    files = source_files(project)
    cid = time.strftime("%Y%m%d-%H%M%S")
    root = _snap_root(project)
    d = root / cid
    n = 1
    while d.exists():
        n += 1
        d = root / ("%s-%d" % (cid, n))
    for rel, p in files.items():
        dst = d / "files" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    _write_json(d / "manifest.json", {"id": d.name, "time": time.time(), "label": label, "files": sorted(files)})
    for old in [s for s in list_snapshots(project) if s["id"] != protect][KEEP_SNAPSHOTS:]:
        shutil.rmtree(root / old["id"], ignore_errors=True)
    return d.name


def restore_snapshot(project: str, cid: str) -> dict:
    """把源码恢复到检查点（检查点之后新增的源文件删掉）。恢复前先把当前源码存一个检查点，可以再恢复回来。"""
    d = _snap_root(project) / cid
    man = _read_json(d / "manifest.json")
    if not man:
        raise ValueError("没有检查点 %s" % cid)
    undo = save_snapshot(project, "恢复到 %s 之前" % cid, protect=cid)
    base = Path(project).parent
    keep = set(man["files"])
    removed = []
    for rel, p in source_files(project).items():
        if rel not in keep:
            p.unlink()
            removed.append(rel)
    written = []
    for rel in man["files"]:
        src, dst = d / "files" / rel, base / rel
        if not dst.is_file() or _sha1(dst) != _sha1(src):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            written.append(rel)
    return {"restored": cid, "label": man.get("label", ""), "written": written, "removed": removed, "undo_checkpoint": undo}


# ─────────────────────────── 新建模块 / 类 ───────────────────────────

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_BUILD_CS = '''using UnrealBuildTool;

public class {name} : ModuleRules
{{
	public {name}(ReadOnlyTargetRules Target) : base(Target)
	{{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[] {{ "Core", "CoreUObject", "Engine", "InputCore" }});
		PrivateDependencyModuleNames.AddRange(new string[] {{ }});
	}}
}}
'''

_TARGET_CS = '''using UnrealBuildTool;
using System.Collections.Generic;

public class {target}Target : TargetRules
{{
	public {target}Target(TargetInfo Target) : base(Target)
	{{
		Type = TargetType.{kind};
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("{module}");
	}}
}}
'''


def add_module(project: str, name: str = "") -> dict:
    """给工程加一个运行时 C++ 模块（Source/<name>）。工程还没有 C++ 时这是主模块，并生成 Game / Editor 两个 Target。"""
    proj = Path(project)
    data = _read_json(proj)
    if not data:
        raise ValueError("读不了 %s" % project)
    name = name or proj.stem
    if not _IDENT.match(name):
        raise ValueError("模块名 %r 只能用字母、数字、下划线，且不能以数字开头" % name)
    mods = data.setdefault("Modules", [])
    if any(m.get("Name") == name for m in mods):
        raise ValueError("模块 %s 已存在" % name)
    src = proj.parent / "Source"
    d = src / name
    if d.exists():
        raise ValueError("%s 已存在" % d)
    primary = not mods
    created = []

    def write(p: Path, text: str):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        created.append(str(p))
    write(d / ("%s.Build.cs" % name), _BUILD_CS.format(name=name))
    write(d / "Public" / ("%s.h" % name), '#pragma once\n\n#include "CoreMinimal.h"\n')
    impl = ('IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, {n}, "{n}");' if primary
            else "IMPLEMENT_GAME_MODULE(FDefaultGameModuleImpl, {n});").format(n=name)
    write(d / "Private" / ("%s.cpp" % name), '#include "%s.h"\n#include "Modules/ModuleManager.h"\n\n%s\n' % (name, impl))
    targets = sorted(src.glob("*.Target.cs"))
    if not targets:
        for kind, suffix in (("Game", ""), ("Editor", "Editor")):
            write(src / ("%s%s.Target.cs" % (proj.stem, suffix)), _TARGET_CS.format(target=proj.stem + suffix, kind=kind, module=name))
    else:
        for t in targets:
            text = t.read_text(encoding="utf-8-sig")
            lines = text.splitlines()
            idx = max((i for i, ln in enumerate(lines) if "ExtraModuleNames" in ln), default=-1)
            if idx < 0:
                continue
            indent = re.match(r"\s*", lines[idx]).group(0)
            lines.insert(idx + 1, '%sExtraModuleNames.Add("%s");' % (indent, name))
            t.write_text("\n".join(lines) + "\n", encoding="utf-8")
            created.append(str(t) + "（加了 ExtraModuleNames）")
    mods.append({"Name": name, "Type": "Runtime", "LoadingPhase": "Default"})
    _write_json(proj, data)
    return {"module": name, "primary": primary, "files": created}


# 编辑器没连上时也能用的常用父类：名字 → (C++ 名, 模块, include, 种类)
_COMMON_PARENTS = {
    "Object": ("UObject", "CoreUObject", "UObject/Object.h", "object"),
    "Actor": ("AActor", "Engine", "GameFramework/Actor.h", "actor"),
    "Pawn": ("APawn", "Engine", "GameFramework/Pawn.h", "actor"),
    "Character": ("ACharacter", "Engine", "GameFramework/Character.h", "actor"),
    "PlayerController": ("APlayerController", "Engine", "GameFramework/PlayerController.h", "actor"),
    "GameModeBase": ("AGameModeBase", "Engine", "GameFramework/GameModeBase.h", "actor"),
    "GameStateBase": ("AGameStateBase", "Engine", "GameFramework/GameStateBase.h", "actor"),
    "PlayerState": ("APlayerState", "Engine", "GameFramework/PlayerState.h", "actor"),
    "HUD": ("AHUD", "Engine", "GameFramework/HUD.h", "actor"),
    "ActorComponent": ("UActorComponent", "Engine", "Components/ActorComponent.h", "component"),
    "SceneComponent": ("USceneComponent", "Engine", "Components/SceneComponent.h", "component"),
    "StaticMeshComponent": ("UStaticMeshComponent", "Engine", "Components/StaticMeshComponent.h", "component"),
    "GameInstance": ("UGameInstance", "Engine", "Engine/GameInstance.h", "object"),
    "BlueprintFunctionLibrary": ("UBlueprintFunctionLibrary", "Engine", "Kismet/BlueprintFunctionLibrary.h", "library"),
    "GameInstanceSubsystem": ("UGameInstanceSubsystem", "Engine", "Subsystems/GameInstanceSubsystem.h", "object"),
    "WorldSubsystem": ("UWorldSubsystem", "Engine", "Subsystems/WorldSubsystem.h", "object"),
    "DataAsset": ("UDataAsset", "Engine", "Engine/DataAsset.h", "object"),
    "PrimaryDataAsset": ("UPrimaryDataAsset", "Engine", "Engine/DataAsset.h", "object"),
    "UserWidget": ("UUserWidget", "UMG", "Blueprint/UserWidget.h", "object"),
    "DeveloperSettings": ("UDeveloperSettings", "DeveloperSettings", "Engine/DeveloperSettings.h", "object"),
}


def _strip_prefix(name: str) -> str:
    return name[1:] if len(name) > 1 and name[0] in "AU" and name[1].isupper() else name


def common_parent(name: str) -> Optional[dict]:
    hit = _COMMON_PARENTS.get(_strip_prefix(name))
    if not hit:
        return None
    cpp, module, include, kind = hit
    return {"cpp_name": cpp, "module": module, "include": include, "is_actor": kind == "actor",
            "is_component": kind == "component", "library": kind == "library"}


def project_parent(project: str, name: str) -> Optional[dict]:
    """父类是工程里的 C++ 类时，从头文件里找。"""
    want = {name, "A" + _strip_prefix(name), "U" + _strip_prefix(name)}
    for t in project_types(project):
        if t["kind"] == "UCLASS" and t["name"] in want:
            chain, cur, seen = [], t, set()
            types = {x["name"]: x for x in project_types(project)}
            while cur and cur["name"] not in seen:
                seen.add(cur["name"])
                chain.append(cur["parent"])
                cur = types.get(cur["parent"])
            base = common_parent(chain[-1]) if chain else None
            return {"cpp_name": t["name"], "module": t["module"], "include": t["include"],
                    "is_actor": t["name"].startswith("A"), "is_component": bool(base and base["is_component"]),
                    "library": bool(base and base["library"]), "in_project": True}
    return None


def new_class(project: str, name: str, parent: dict, module: str = "", folder: str = "") -> dict:
    """按父类生成 .h / .cpp（导出宏、include、GENERATED_BODY、默认不 Tick），必要时给 Build.cs 加父类所在模块。"""
    base_name = _strip_prefix(name.strip())
    if not _IDENT.match(base_name):
        raise ValueError("类名 %r 不合法" % name)
    mods = [m for m in modules(project) if m["dir"].is_dir()]
    mod = next((m for m in mods if m["name"] == module), None) if module else \
        next((m for m in mods if m["owner"] == "project"), None)
    if mod is None:
        raise ValueError("没有模块 %s（工程的模块：%s）" % (module, "、".join(m["name"] for m in mods) or "无"))
    pcpp = parent["cpp_name"]
    prefix = "A" if parent.get("is_actor") else "U"
    cpp = prefix + base_name
    folder = folder.strip("/\\")
    hdir = (mod["dir"] / "Public" if mod["split"] else mod["dir"]) / folder
    sdir = (mod["dir"] / "Private" if mod["split"] else mod["dir"]) / folder
    h, c = hdir / ("%s.h" % base_name), sdir / ("%s.cpp" % base_name)
    if h.exists() or c.exists():
        raise ValueError("%s 已存在" % (h if h.exists() else c))
    if any(t["name"] == cpp for t in project_types(project)):
        raise ValueError("工程里已经有类 %s" % cpp)
    api = mod["name"].upper() + "_API"
    include_self = ("%s/%s.h" % (folder.replace("\\", "/"), base_name)) if (folder and mod["split"]) else "%s.h" % base_name
    if parent.get("is_actor"):
        uclass, body_h = "UCLASS()", "public:\n\t%s();\n\nprotected:\n\tvirtual void BeginPlay() override;\n" % cpp
        body_c = ("%s::%s()\n{\n\t// No per-frame update by default: turn ticking on only if this actor really needs it\n"
                  "\tPrimaryActorTick.bCanEverTick = false;\n}\n\nvoid %s::BeginPlay()\n{\n\tSuper::BeginPlay();\n}\n") % (cpp, cpp, cpp)
    elif parent.get("is_component"):
        uclass = "UCLASS(ClassGroup = (Custom), meta = (BlueprintSpawnableComponent))"
        body_h = "public:\n\t%s();\n\nprotected:\n\tvirtual void BeginPlay() override;\n" % cpp
        body_c = ("%s::%s()\n{\n\t// No per-frame update by default: turn ticking on only if this component really needs it\n"
                  "\tPrimaryComponentTick.bCanEverTick = false;\n}\n\nvoid %s::BeginPlay()\n{\n\tSuper::BeginPlay();\n}\n") % (cpp, cpp, cpp)
    elif parent.get("library"):
        uclass, body_h, body_c = "UCLASS()", "public:\n", ""
    else:
        uclass, body_h, body_c = "UCLASS(BlueprintType, Blueprintable)", "public:\n", ""
    header = ('#pragma once\n\n#include "CoreMinimal.h"\n#include "%s"\n#include "%s.generated.h"\n\n%s\nclass %s %s : public %s\n'
              '{\n\tGENERATED_BODY()\n\n%s};\n') % (parent["include"], base_name, uclass, api, cpp, pcpp, body_h)
    source = '#include "%s"\n%s' % (include_self, ("\n" + body_c) if body_c else "")
    hdir.mkdir(parents=True, exist_ok=True)
    sdir.mkdir(parents=True, exist_ok=True)
    h.write_text(header, encoding="utf-8")
    c.write_text(source, encoding="utf-8")
    out = {"class": cpp, "module": mod["name"], "header": str(h), "source": str(c), "include": include_self}
    dep = parent.get("module") or ""
    if dep and dep != mod["name"] and dep not in mod["deps"]["public"] + mod["deps"]["private"]:
        if add_dependency(mod["build_cs"], dep):
            out["added_dependency"] = "%s 加进了 %s 的 PublicDependencyModuleNames" % (dep, mod["build_cs"].name)
    return out


def add_dependency(build_cs: Path, dep: str, public: bool = True) -> bool:
    try:
        text = build_cs.read_text(encoding="utf-8-sig")
    except OSError:
        return False
    kind = "Public" if public else "Private"
    m = re.search(r"%sDependencyModuleNames\s*\.\s*AddRange\s*\(\s*new\s+string\s*\[\s*\]\s*\{([^}]*)\}" % kind, text, re.S)
    if m:
        body = m.group(1).rstrip()
        new_body = (body + ', "%s" ' % dep) if body.strip() else ' "%s" ' % dep
        text = text[:m.start(1)] + new_body + text[m.end(1):]
    else:
        m = re.search(r"PCHUsage[^;]*;", text)
        if not m:
            return False
        text = text[:m.end()] + '\n\t\t%sDependencyModuleNames.Add("%s");' % (kind, dep) + text[m.end():]
    build_cs.write_text(text, encoding="utf-8")
    return True


# ─────────────────────────── 编译错误 / 静态检查 ───────────────────────────

_ERR_PATTERNS = [
    re.compile(r"^\s*(?P<file>[A-Za-z]:[^()\r\n]+?)\((?P<line>\d+)(?:,(?P<col>\d+))?\)\s*:\s*(?:fatal\s+)?error\s+(?P<code>[A-Z]+\d+)\s*:\s*(?P<msg>.*)$"),
    re.compile(r"^\s*(?P<file>[A-Za-z]:[^()\r\n]+?)\((?P<line>\d+)\)\s*:\s*Error:\s*(?P<msg>.*)$"),             # UHT
    re.compile(r"^\s*(?P<file>[^\s:]+\.(?:obj|lib|dll))\s*:\s*(?:fatal\s+)?error\s+(?P<code>LNK\d+)\s*:\s*(?P<msg>.*)$"),
    re.compile(r"^\s*(?:ERROR|Error):\s*(?P<msg>.+)$"),                                                       # UBT 自己
]

_HINTS = {
    "LNK2019": "链接不到这个符号：多半是 Build.cs 缺了它所在的模块（ue_cpp_info(class=…) 查 module，加进 PublicDependencyModuleNames），"
               "或者函数只声明了没实现、别的模块的函数没有 XXX_API 导出",
    "LNK2001": "同 LNK2019：缺模块依赖，或声明了没实现（含 UFUNCTION 的 _Implementation / 虚函数）",
    "LNK1120": "上面那些链接错误的汇总，修掉它们即可",
    "C2065": "未声明的标识符：缺 #include（ue_cpp_info(class=…) 查 include 路径）或拼错",
    "C3861": "找不到函数：缺 #include 或拼错",
    "C2027": "用了只前置声明的类型：在 .cpp 里 #include 它的头文件",
    "C2039": "不是这个类的成员：拼错、引擎版本里没有，或缺 #include（ue_api_describe 查当前引擎的真实接口）",
    "C2504": "基类未定义：缺父类的 #include",
    "C2259": "不能实例化抽象类：有纯虚函数没实现",
    "C1083": "打不开 include 文件：路径不对，或 Build.cs 缺这个头文件所在的模块",
    "C2664": "参数类型不匹配：看函数签名（ue_api_describe）",
    "C4430": "缺类型说明符：多半是类型没 #include 或拼错",
}


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("mbcs" if sys.platform == "win32" else "latin-1", errors="replace")


def _snippet(file: str, line: int, ctx: int = 2) -> str:
    try:
        lines = Path(file).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return ""
    lo, hi = max(0, line - 1 - ctx), min(len(lines), line + ctx)
    return "\n".join("%s%5d| %s" % (">" if i + 1 == line else " ", i + 1, lines[i]) for i in range(lo, hi))


def parse_errors(text: str) -> Tuple[List[dict], int]:
    """编译输出 → ([{file, line, code, message, snippet, hint}], 错误总数)。去重，最多 MAX_ERRORS 条。"""
    seen, out = set(), []
    total = 0
    for raw in text.splitlines():
        for pat in _ERR_PATTERNS:
            m = pat.match(raw)
            if not m:
                continue
            g = m.groupdict()
            msg = (g.get("msg") or "").strip()
            if pat is _ERR_PATTERNS[3] and ("error(s)" in msg.lower() or not msg):
                break
            key = (g.get("file"), g.get("line"), g.get("code"), msg[:120])
            if key in seen:
                break
            seen.add(key)
            total += 1
            if len(out) < MAX_ERRORS:
                e = {"message": msg}
                if g.get("file"):
                    e["file"] = g["file"].strip()
                if g.get("line"):
                    e["line"] = int(g["line"])
                    e["snippet"] = _snippet(e["file"], e["line"])
                if g.get("code"):
                    e["code"] = g["code"]
                    if g["code"] in _HINTS:
                        e["hint"] = _HINTS[g["code"]]
                elif pat is _ERR_PATTERNS[1]:
                    e["code"] = "UHT"
                    e["hint"] = "反射宏（UCLASS / UPROPERTY / UFUNCTION …）写法不对：看信息里说的说明符"
                if "Live Coding is active" in msg:
                    e["hint"] = "这个工程的编辑器还开着（Live Coding 占着）：完整编译要先关掉它"
                out.append(e)
            break
    return out, total


_RAW_MEMBER = re.compile(r"^\s*(?:mutable\s+)?(?:class\s+)?([UA][A-Z]\w*)\s*\*\s*(\w+)\s*(?:=\s*nullptr\s*)?;")
_CONTAINER_MEMBER = re.compile(r"^\s*T(?:Array|Set|Map)\s*<.*\b[UA][A-Z]\w*\s*\*.*>\s*\w+\s*(?:=\s*\{\s*\}\s*)?;")
_OBJPTR_MEMBER = re.compile(r"^\s*TObjectPtr\s*<\s*\w+\s*>\s*(\w+)\s*(?:=\s*nullptr\s*)?;")
_NEW_UOBJECT = re.compile(r"\bnew\s+([UA][A-Z]\w*)\s*[(;]")
_TICK_ON = re.compile(r"\b(PrimaryActorTick|PrimaryComponentTick)\.bCanEverTick\s*=\s*true")


def lint(files: List[Path]) -> List[dict]:
    """内存安全 / 性能的静态检查（只看给的文件）：
    - UObject 指针成员没有 UPROPERTY：GC 看不见它，对象被回收后变成野指针
    - new 一个 UObject / AActor：必须 NewObject / SpawnActor / CreateDefaultSubobject
    - 打开了 Tick：确认真的需要每帧更新"""
    out = []
    for p in files:
        try:
            lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        is_header = p.suffix.lower() in HEADER_EXT
        prev = ""
        depth = 0
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if is_header and depth == 1 and "(" not in s:
                m = _RAW_MEMBER.match(ln) or _CONTAINER_MEMBER.match(ln) or _OBJPTR_MEMBER.match(ln)
                if m and not prev.startswith("UPROPERTY"):
                    out.append({"file": str(p), "line": i, "rule": "uobject-pointer-without-uproperty",
                                "message": "UObject 指针成员没有 UPROPERTY()：垃圾回收看不见这个引用，对象可能被回收后变成野指针。"
                                           "加 UPROPERTY()（用 TObjectPtr<>），不想持有就用 TWeakObjectPtr<>"})
            m = _NEW_UOBJECT.search(ln)
            if m:
                out.append({"file": str(p), "line": i, "rule": "new-uobject",
                            "message": "%s 是 UObject：不能 new，用 NewObject<>() / GetWorld()->SpawnActor<>() / CreateDefaultSubobject<>()" % m.group(1)})
            if _TICK_ON.search(ln):
                out.append({"file": str(p), "line": i, "rule": "tick-enabled",
                            "message": "打开了每帧 Tick：确认真的需要每帧更新；只是偶尔更新就用定时器（FTimerManager）或事件"})
            if s and not s.startswith("//"):
                prev = s
            # 只数到类体这一层（类体内 depth == 1，函数体更深）
            depth += ln.count("{") - ln.count("}")
            depth = max(depth, 0)
    return out


# ─────────────────────────── UBT 完整编译 ───────────────────────────

def parallel_actions() -> int:
    free = sysmem.free_commit_gb()
    cpus = os.cpu_count() or 4
    if free is None:
        return max(1, min(cpus, 4))
    return max(1, min(cpus, int((free - 6) / GB_PER_ACTION)))


def ubt_log() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "UnrealBuildTool" / "Log.txt"


def run_ubt(engine_dir: str, project: str, log_path: Path, progress: Optional[Callable[[str], None]] = None,
            should_stop: Optional[Callable[[], bool]] = None) -> dict:
    """UnrealBuildTool 编译编辑器目标。返回 {success, rc, errors, error_count, note, seconds, log}。"""
    target = editor_target(project)
    if not target:
        return {"success": False, "note": "Source/ 下没有 Editor 类型的 .Target.cs（用 ue_cpp_new_class 或 add_module 生成）"}
    free = sysmem.free_commit_gb()
    if free is not None and free < MIN_FREE_GB_TO_BUILD:
        return {"success": False, "note": "系统可提交内存只剩 %.1f GB（< %d GB），现在编译可能把系统内存吃光，先关掉用不着的程序" % (free, MIN_FREE_GB_TO_BUILD)}
    n = parallel_actions()
    bat = Path(engine_dir) / "Build" / "BatchFiles" / "Build.bat"
    cmd = [str(bat), target, "Win64", "Development", "-Project=%s" % Path(project).resolve(), "-WaitMutex",
           "-NoHotReloadFromIDE", "-MaxParallelActions=%d" % n,
           "-Log=%s" % log_path.with_name("ubt.txt")]          # 自己的 UBT 日志：同时跑的另一个 UBT 不会抢 Log.txt
    log_path.parent.mkdir(parents=True, exist_ok=True)
    job = sysmem.ProcessJob(limit_gb=max(4.0, (free or 16) - 4))
    t0 = time.time()
    note = ""
    with open(log_path, "wb") as f:
        proc = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=str(bat.parent),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        job.assign(proc)
        last = 0.0
        while proc.poll() is None:
            time.sleep(0.5)
            if should_stop is not None and should_stop():
                job.terminate()
                note = "用户停止了编译"
                break
            free = sysmem.free_commit_gb()
            if free is not None and free < MIN_FREE_GB_WHILE_BUILDING:
                job.terminate()
                note = "系统可提交内存降到 %.1f GB，已终止编译（避免卡死电脑）。关掉用不着的程序后再编" % free
                break
            if time.time() - t0 > BUILD_TIMEOUT:
                job.terminate()
                note = "编译超过 %d 分钟，已终止" % (BUILD_TIMEOUT // 60)
                break
            if progress is not None and time.time() - last > 3:
                last = time.time()
                progress("UnrealBuildTool 编译中（%d 个并行，%.0f 秒）%s" % (n, last - t0, _last_progress_line(log_path)))
        proc.wait()
    job.close()
    text = _decode(log_path.read_bytes())
    errors, total = parse_errors(text)
    ok = proc.returncode == 0 and not note
    res = {"success": ok, "rc": proc.returncode, "seconds": round(time.time() - t0), "parallel": n, "log": str(log_path)}
    if note:
        res["note"] = note
    if not ok:
        res["errors"], res["error_count"] = errors, total
        if not errors and not note:
            res["tail"] = text[-3000:]
    return res


def _last_progress_line(log_path: Path) -> str:
    """UBT 输出里最近的 [n/m] 进度。"""
    try:
        with open(log_path, "rb") as f:
            f.seek(max(0, log_path.stat().st_size - 4000))
            tail = _decode(f.read())
    except OSError:
        return ""
    hits = re.findall(r"\[(\d+)/(\d+)\]", tail)
    return "：%s/%s" % hits[-1] if hits else ""


def live_errors(since: float) -> Tuple[List[dict], int, str]:
    """Live Coding 失败后从 UnrealBuildTool 的日志里读错误（Live Coding 也是调 UBT 编译的）。"""
    log = ubt_log()
    try:
        if log.stat().st_mtime < since - 1:
            return [], 0, ""
        text = _decode(log.read_bytes())
    except OSError:
        return [], 0, ""
    errors, total = parse_errors(text)
    return errors, total, ("" if errors else text[-3000:])
