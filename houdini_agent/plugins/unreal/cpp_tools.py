# -*- coding: utf-8 -*-
"""Agent 的 C++ 工具（ue_cpp_*）：App 侧执行，编辑器开着时经 Bridge 查类信息、做 Live Coding。"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

from houdini_agent.plugins.unreal import cpp


def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_PROJECT = {"type": "string", "description": ".uproject 路径；不给就用当前连着的编辑器的工程"}

TOOLS = [
    _fn("ue_cpp_info", "UE 工程的 C++ 概况：代码模块（Build.cs 依赖、反射类）、VS 工具链是否装好、Live Coding 状态、"
        "自上次编译成功以来改了哪些源文件、下一次编译会走哪条路（live / full 及原因）、源码检查点、改动文件的内存安全检查。"
        "class=类名（Actor、UUserWidget、工程里的类…）时给这个类的 C++ 名、所在模块（加进 Build.cs 的）、#include 路径、头文件位置、父类链。"
        "写 UE C++ 前先 run_skill('ue-cpp')。",
        {"project": _PROJECT, "class": {"type": "string"}}),
    _fn("ue_cpp_new_class", "新建 C++ 类：按父类生成 .h / .cpp（正确的导出宏、#include、GENERATED_BODY；Actor / 组件默认不 Tick），"
        "父类在别的模块时自动加进 Build.cs 依赖。工程还没有 C++（纯蓝图工程）时先建主模块和 Target（工程从此变成 C++ 工程，"
        "需要装 VS 的 C++ 工具链）。生成后用 write_file / edit_file 写实现，再 ue_cpp_build（新类要完整编译、重启编辑器）。",
        {"project": _PROJECT, "name": {"type": "string", "description": "类名，不带 A / U 前缀也行"},
         "parent": {"type": "string", "description": "父类：Actor（默认）、ActorComponent、SceneComponent、Character、Object、"
                                                     "BlueprintFunctionLibrary、GameInstanceSubsystem、WorldSubsystem、UserWidget、DataAsset…或工程里的类"},
         "module": {"type": "string", "description": "放进哪个模块，默认工程主模块"},
         "folder": {"type": "string", "description": "模块里的子目录，如 Gameplay/Weapons"}}, ["name"]),
    _fn("ue_cpp_build", "编译工程的 C++ 并让编辑器用上。mode=auto（默认）自动选路：只改了 .cpp → Live Coding 热补丁"
        "（几秒到几十秒，编辑器不用重启）；改了头文件、新增 / 删除文件、改了 Build.cs / Target.cs / 模块 → 完整编译："
        "保存全部、关掉编辑器、UnrealBuildTool 编译、成功后重开工程（失败时编辑器保持关闭，修好再调一次）。"
        "按可提交内存限制并行编译数，内存吃紧时终止编译。返回编译错误（文件、行、错误码、源码片段、修法提示）、"
        "改动文件的内存安全检查；成功时存源码检查点（ue_cpp_restore 回滚）。mode=full 强制完整编译。",
        {"project": _PROJECT, "mode": {"type": "string", "enum": ["auto", "live", "full"]}}),
    _fn("ue_cpp_restore", "C++ 源码检查点（每次编译成功自动存一份工程 Source）：不给 checkpoint 列出全部，"
        "给了就把源码恢复到那里（之后新增的源文件会删掉；恢复前先把当前源码存一个检查点，可以再恢复回来）。"
        "恢复后要 ue_cpp_build 才生效。",
        {"project": _PROJECT, "checkpoint": {"type": "string"}}),
]

NAMES = {t["function"]["name"] for t in TOOLS}
READONLY = {"ue_cpp_info"}


def _progress(ctx, tool):
    prog = getattr(ctx, "app_tool_progress", None)
    return (lambda text: prog(tool, text)) if prog else None


def _context(kw) -> Dict[str, Any]:
    """{project, engine_dir, connected(连着的编辑器开的就是这个工程), dirty}。"""
    from houdini_agent.plugins.unreal import agent_tools
    want = str(kw.get("project") or "").strip()
    try:
        project, engine_dir, _loaded, dirty, live = agent_tools._project_context({})
    except LookupError:
        project, engine_dir, dirty, live = "", "", [], False
    if want and (not project or os.path.normcase(os.path.abspath(want)) != os.path.normcase(os.path.abspath(project))):
        project, engine_dir, _loaded, dirty, live = agent_tools._project_context({"project": want})
        live = False
    if not project:
        raise LookupError
    return {"project": project, "engine_dir": engine_dir, "connected": live, "dirty": dirty}


def _ue(name, args=None, timeout=None):
    from houdini_agent.plugins.unreal import client
    return client.call(name, args or {}, timeout=timeout)


def _class_info(c, name) -> Optional[dict]:
    """父类 / 查询的类：先问编辑器（任何原生类），再找工程源码，再查常用父类表。"""
    if c["connected"]:
        try:
            r = _ue("code_class_info", {"name": name})
            if r.get("success"):
                return r["result"]
        except Exception:
            pass
    return cpp.project_parent(c["project"], name) or cpp.common_parent(name)


def info(ctx, kw):
    c = _context(kw)
    project = c["project"]
    if kw.get("class"):
        hit = _class_info(c, str(kw["class"]))
        if not hit:
            return {"success": False, "error": "找不到 C++ 类 %s%s" % (kw["class"], "" if c["connected"] else
                                                                     "（编辑器没连上时只认工程里的类和常用父类）")}
        return {"success": True, "result": hit}
    mods = cpp.modules(project)
    types = cpp.project_types(project)
    out = {"project": project, "modules": [], "msvc": cpp.find_msvc() or "没找到装了「使用 C++ 的桌面开发」的 Visual Studio / Build Tools"}
    for m in mods:
        mine = [t for t in types if t["module"] == m["name"]]
        out["modules"].append({"name": m["name"], "owner": m["owner"], "type": m["type"], "dir": str(m["dir"]),
                               "public_deps": m["deps"]["public"], "private_deps": m["deps"]["private"],
                               "types": ["%s %s : %s" % (t["kind"], t["name"], t["parent"] or "") for t in mine[:60]],
                               "type_count": len(mine)})
    if not mods:
        out["note"] = "纯蓝图工程（还没有 C++ 模块）：ue_cpp_new_class 会先建主模块"
    ch = cpp.changes(project)
    out["changes"] = {k: ch[k][:40] for k in ("added", "removed", "modified")}
    out["next_build"] = ch["route"]
    if ch["full_reasons"]:
        out["full_build_because"] = ch["full_reasons"]
    if ch["live_patches_not_on_disk"]:
        out["warning"] = ("上次是 Live Coding 热补丁：补丁只在当时的编辑器进程里，磁盘上的模块还是旧的。"
                          "由 Agent 重开工程时会先完整编译；用户自己重开前要先 ue_cpp_build(mode='full')")
    if c["connected"]:
        try:
            r = _ue("code_live_status")
            out["live_coding"] = r.get("result") if r.get("success") else r.get("error")
        except Exception as e:
            out["live_coding"] = str(e)
    changed = [Path(project).parent / r for r in ch["added"] + ch["modified"] if not r.endswith(".cs")]
    issues = cpp.lint(changed)
    if issues:
        out["checks"] = issues[:30]
    out["checkpoints"] = [{"id": s["id"], "label": s["label"]} for s in cpp.list_snapshots(project)]
    return {"success": True, "result": out}


def new_class(ctx, kw):
    c = _context(kw)
    project = c["project"]
    parent_name = str(kw.get("parent") or "Actor")
    parent = _class_info(c, parent_name)
    if not parent:
        return {"success": False, "error": "找不到父类 %s（编辑器开着时任何引擎类都行；没开时只认工程里的类和常用父类，"
                                           "如 Actor、ActorComponent、Object、UserWidget）" % parent_name}
    if parent.get("deprecated"):
        return {"success": False, "error": "%s 已弃用，换一个父类" % parent.get("cpp_name")}
    out = {}
    if not cpp.modules(project):
        out["new_module"] = cpp.add_module(project)
    try:
        out.update(cpp.new_class(project, str(kw.get("name") or ""), parent, str(kw.get("module") or ""), str(kw.get("folder") or "")))
    except ValueError as e:
        return {"success": False, "error": str(e)}
    if not cpp.find_msvc():
        out["warning"] = "没找到 VS 的 C++ 工具链：编译前要装 Visual Studio（或 Build Tools）的「使用 C++ 的桌面开发」"
    out["next"] = "用 write_file / edit_file 写实现，然后 ue_cpp_build（新类要完整编译，会保存并重启编辑器）"
    return {"success": True, "result": out}


def _changed_paths(project, ch):
    return [Path(project).parent / r for r in ch["added"] + ch["modified"] if not r.endswith(".cs")]


def _live(ctx, c, ch) -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import client, setup
    project = c["project"]
    try:
        st = _ue("code_live_status")
    except LookupError:
        return {"success": False, "error": "编辑器没连上，Live Coding 用不了"}
    if not st.get("success"):
        return {"success": False, "error": st.get("error")}
    s = st["result"]
    if not s.get("available") or (not s.get("enabled_for_session") and not s.get("can_enable")):
        return {"success": False, "error": "这个编辑器用不了 Live Coding：%s。用 mode='full'" % (s.get("why_not") or "没有 Live Coding 模块")}
    missing = [m["name"] for m in cpp.modules(project) if m["type"] == "Runtime" and m["name"] not in (s.get("loaded_project_modules") or [])]
    if missing:
        return {"success": False, "error": "模块 %s 没有加载（新模块或上次没编过），Live Coding 补不了，用 mode='full'" % "、".join(missing)}
    free = cpp.sysmem.free_commit_gb()
    if free is not None and free < cpp.MIN_FREE_GB_TO_BUILD:
        return {"success": False, "error": "系统可提交内存只剩 %.1f GB，先不编译（会把正在用的 UE 挤崩）" % free}
    pid = next((b.get("pid") for b in client.discover() if b.get("active")), None)
    t0 = time.time()
    prog = _progress(ctx, "ue_cpp_build")
    if prog:
        prog("Live Coding 编译中（编辑器暂时不响应）")
    try:
        r = _ue("code_live_compile", timeout=1800)
    except Exception as e:
        if pid and pid not in setup.running_editors():
            out = {"success": False, "crashed": True,
                   "error": "Live Coding 时编辑器崩溃了（%s）。新代码多半有空指针 / 野指针：按 crash 里的调用栈定位，"
                            "修好后用 ue_setup(action='launch') 重开（会先完整编译）" % e}
            rep = setup.crash_report(project, t0)
            if rep:
                out["crash"] = rep
            return out
        return {"success": False, "error": "等 Live Coding 结果时出错：%s。稍后 ue_cpp_info 看 live_coding 状态" % e}
    if not r.get("success"):
        return {"success": False, "error": r.get("error")}
    res = r["result"]
    out = {"route": "live", "result": res, "seconds": round(time.time() - t0)}
    if res in ("Success", "NoChanges"):
        out["checkpoint"] = cpp.record_build(project, "live", "Live Coding 成功")
        out["note"] = ("已热补丁到运行中的编辑器。补丁只在这个编辑器进程里：之后由 Agent 重开工程会先完整编译；"
                       "已放进关卡的实例要重新生成 / 重新打开关卡才走新代码")
        issues = cpp.lint(_changed_paths(project, ch))
        if issues:
            out["checks"] = issues[:30]
        return {"success": True, "result": out}
    errors, total, tail = cpp.live_errors(t0)
    out.update({"errors": errors, "error_count": total})
    if tail:
        out["log_tail"] = tail
    if res == "CompileStillActive":
        out["hint"] = "上一次 Live Coding 还在编：等一会儿再调"
    return {"success": False, "error": "Live Coding %s" % res, "result": out}


def _full(ctx, c, ch) -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import agent_tools
    project = c["project"]
    if not cpp.find_msvc():
        return {"success": False, "error": "没找到 VS 的 C++ 工具链（Visual Studio 或 Build Tools 的「使用 C++ 的桌面开发」），装好再编译"}
    reopen, old, level = False, set(), ""
    if c["connected"]:
        ok, msg, old, level = agent_tools._close_editor(c["dirty"])
        if not ok:
            return {"success": False, "error": msg + "：没有编译"}
        reopen = True
    log = cpp.state_dir(project) / "build.log"
    r = cpp.run_ubt(c["engine_dir"], project, log, _progress(ctx, "ue_cpp_build"), getattr(ctx, "app_stop_requested", None))
    r["route"] = "full"
    if ch["full_reasons"]:
        r["why_full"] = ch["full_reasons"]
    if not r["success"]:
        if reopen:
            r["editor"] = "编辑器保持关闭：修好后再 ue_cpp_build 会编译并重开；放弃修改就 ue_cpp_restore 恢复源码再编译"
        return {"success": False, "error": r.get("note") or "编译失败（%d 个错误）" % r.get("error_count", 0), "result": r}
    r["checkpoint"] = cpp.record_build(project, "full", "完整编译成功")
    issues = cpp.lint(_changed_paths(project, ch))
    if issues:
        r["checks"] = issues[:30]
    if reopen:
        res = agent_tools._reopen_editor(ctx, "ue_cpp_build", project, c["engine_dir"], old, "编译成功", level)
        r["editor"] = res.get("result") or res.get("error")
        if not res.get("success"):
            r["hint"] = "编辑器没能正常打开：ue_status 看 debug.recent_crashes（新代码在启动时崩溃的话按调用栈修）"
            return {"success": False, "error": res.get("error"), "result": r}
    return {"success": True, "result": r}


def build(ctx, kw):
    c = _context(kw)
    project = c["project"]
    mode = str(kw.get("mode") or "auto")
    if not cpp.modules(project):
        return {"success": False, "error": "工程还没有 C++ 模块：先 ue_cpp_new_class"}
    ch = cpp.changes(project)
    route = "full" if mode == "full" else ch["route"]
    if mode == "live" and route == "full":
        return {"success": False, "error": "这次改动 Live Coding 处理不了：%s。用 mode='auto' 或 'full'" % "；".join(ch["full_reasons"])}
    if route == "none" and not ch["live_patches_not_on_disk"]:
        return {"success": True, "result": {"route": "none", "note": "自上次编译成功以来源码没有变化"}}
    if route in ("live", "none") and not c["connected"]:
        route = "full"           # 编辑器没开：直接完整编译
    return _live(ctx, c, ch) if route in ("live", "none") else _full(ctx, c, ch)


def restore(ctx, kw):
    c = _context(kw)
    project = c["project"]
    cid = str(kw.get("checkpoint") or "").strip()
    if not cid:
        return {"success": True, "result": {"checkpoints": [
            {"id": s["id"], "label": s["label"], "files": len(s.get("files") or []),
             "time": time.strftime("%m-%d %H:%M:%S", time.localtime(s["time"]))} for s in cpp.list_snapshots(project)]}}
    try:
        r = cpp.restore_snapshot(project, cid)
    except ValueError as e:
        return {"success": False, "error": str(e)}
    r["next"] = "源码已恢复，ue_cpp_build 后生效"
    return {"success": True, "result": r}


def build_pending_live(ctx, project: str, engine_dir: str) -> str:
    """Agent 打开工程前：上次是 Live Coding（补丁不在磁盘上）就先完整编译。返回给用户看的一句说明（没做时空串）。"""
    if not project or not cpp._state(project).get("live_pending") or not cpp.modules(project):
        return ""
    r = cpp.run_ubt(engine_dir, project, cpp.state_dir(project) / "build.log", _progress(ctx, "ue_setup"),
                    getattr(ctx, "app_stop_requested", None))
    if r["success"]:
        cpp.record_build(project, "full", "打开工程前补完整编译")
        return "打开前先完整编译了 C++（上次的 Live Coding 补丁不在磁盘上）。"
    return ("打开前补完整编译失败（%s），编辑器里跑的是上次完整编译的旧代码；ue_cpp_build 看错误。"
            % (r.get("note") or "%d 个错误" % r.get("error_count", 0)))


def handle(ctx, name: str, kw: dict):
    fn = {"ue_cpp_info": info, "ue_cpp_new_class": new_class, "ue_cpp_build": build, "ue_cpp_restore": restore}[name]
    try:
        return fn(ctx, kw or {})
    except LookupError:
        return {"success": False, "error": "没有连着的 UE 编辑器，也没给 project（.uproject 路径）"}
    except (OSError, ValueError, RuntimeError) as e:
        return {"success": False, "error": str(e)}
