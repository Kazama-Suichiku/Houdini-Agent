# -*- coding: utf-8 -*-
"""不经过 AI 的子命令：脚本、自动化，以及 Claude Code / Codex 等其它 Agent 用（结果输出 JSON）。

    hagent instances                       连着的 Houdini / Unreal / Unity / Blender
    hagent skills                          全部 Skill 的名字和说明
    hagent skill terrain-heightfield       读一份 Skill（后面加 references/xx.md 读它的参考文件）
    hagent context                         当前 .hip、选中节点、网络路径
    hagent tool get_network_structure '{"network_path": "/obj"}'
    hagent tool execute_python @args.json  参数也可以从文件读
    hagent py "print(hou.hipFile.path())"  execute_python 的简写
    hagent tool ue_status                  Unreal / Unity / Blender 的工具名带 ue_ / unity_ / blender_ 前缀
    hagent tools [--app unreal]            列出工具名和说明
    hagent tools create_node               一个工具的完整说明和参数（JSON Schema）
"""

import base64
import contextlib
import json
import sys
import time
from pathlib import Path

from houdini_agent.bridge.client import BridgeClient, registered_ports, registration_for_port

from .term import decode_input


def _quiet():
    """模块里的日志 print 转到标准错误：标准输出只有结果，调用方可以直接解析。"""
    return contextlib.redirect_stdout(sys.stderr)


def _print(obj):
    print(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def _args_json(raw):
    if not raw:
        return {}
    if raw.startswith("@"):
        raw = decode_input(Path(raw[1:]).read_bytes())
    try:
        val = json.loads(raw)
    except ValueError as e:
        raise SystemExit("工具参数不是合法的 JSON：%s\n"
                         "命令行可能吃掉了引号（PowerShell 5.1 会），把参数写进文件再用 @文件 传，例如 @args.json" % e)
    if not isinstance(val, dict):
        raise SystemExit("工具参数必须是 JSON 对象")
    return val


def _client(port, timeout):
    """没指定端口时用最近登记、而且还在线的实例（Houdini 异常退出会留下过期的登记）。"""
    if port is None:
        port = next((p for p in registered_ports() if BridgeClient(port=p).ping(timeout=2.0)), None)
    return BridgeClient(port=port, request_timeout=timeout)


# ─────────────────────────── 工具 ───────────────────────────

APPS = ("houdini", "unreal", "unity", "blender")
# 内置工具表里在 App 进程执行的几个（待办、读文件、联网搜索）：外部 Agent 都有自己的，这里不提供
_APP_ONLY = {"add_todo", "update_todo", "read_file", "read_image", "list_directory", "web_search", "fetch_webpage",
             "execute_shell", "list_skills", "run_skill"}
_HOUDINI_MODULES = ("node_code", "houdini_extra", "scene_panel_tools")


def _schemas(mod):
    tools = getattr(mod, "TOOLS", None) or []
    return tools() if callable(tools) else tools


def _houdini_modules():
    import importlib
    return [importlib.import_module("houdini_agent.core.app_tools." + m) for m in _HOUDINI_MODULES]


def _plugin_module(app):
    from houdini_agent import plugins
    return plugins.tool_module(app) if plugins.is_enabled(app) else None


def catalog(app=None):
    """[(软件, 工具 schema 的 function 部分)]：只列这里真的能调的工具；停用的软件不列。"""
    from houdini_agent import plugins
    out = []
    for name in APPS:
        if app and name != app or not plugins.is_enabled(name):
            continue
        if name == "houdini":
            from houdini_agent.utils.ai_client import HOUDINI_TOOLS
            tools = [t for t in HOUDINI_TOOLS if t["function"]["name"] not in _APP_ONLY]
            for m in _houdini_modules():
                tools += _schemas(m)
        else:
            tools = _schemas(_plugin_module(name))
        out += [(name, t["function"]) for t in tools]
    return out


class _Context:
    """工具模块需要的 App 能力里，命令行下有的那几项。没有 _turn_id：不自动存检查点。"""

    def __init__(self, port, timeout):
        self._port, self._timeout = port, timeout

    def app_houdini_python(self, code, timeout=None, undo_label=""):
        try:
            return _client(self._port, self._timeout).app_exec(code, timeout=timeout or 120.0, undo_label=undo_label)
        except (OSError, RuntimeError) as e:
            return {"success": False, "error": str(e), "stdout": "", "value": None}

    def app_run_tool(self, name, **kwargs):
        return call_tool(name, kwargs, None, self._timeout)

    def app_cache_dir(self):
        from houdini_agent.utils.app_dirs import data_root
        return data_root() / "cache"


def _app_of(name):
    return {"ue": "unreal", "unity": "unity", "blender": "blender"}.get(name.split("_", 1)[0], "houdini")


def call_tool(name, args, port, timeout):
    """按名字调一个工具：带前缀的给对应软件的插件，其余给 Houdini。"""
    app = _app_of(name)
    if app != "houdini":
        mod = _plugin_module(app)
        if mod is None:
            return {"success": False, "error": "%s 插件已停用，在 Houdini Agent 的「插件」页启用后再试。" % app}
        if name in ("blender_render", "blender_bake") and args.get("background"):
            return {"success": False, "error": "后台渲染 / 烘焙要由一直开着的 Houdini Agent 跟踪，命令行里请去掉 background。"}
        if port is not None:
            import importlib
            importlib.import_module("houdini_agent.plugins.%s.client" % app).select(port)
        res = mod.handle(_Context(None, timeout), name, args)
        return res if res is not None else {"success": False, "error": "工具不存在：%s（用 hagent tools --app %s 查看）" % (name, app)}
    if name in ("list_skills", "run_skill"):
        return {"success": False, "error": "读 Skill 用 hagent skills 和 hagent skill <名字>。"}
    if name in _APP_ONLY:
        return {"success": False, "error": "%s 只在 Houdini Agent 里可用（用 hagent tools 查看这里能调的工具）" % name}
    for m in _houdini_modules():
        res = m.handle(_Context(port, timeout), name, args)
        if res is not None:
            return res
    return _client(port, timeout).execute_tool(name, args)


def _save_images(res):
    """截图类工具把图片放在 base64 字段里给模型看：命令行里存成文件，结果里给路径。"""
    if not isinstance(res, dict):
        return res
    many = res.get("_viewport_images") or []
    images = ([res["_viewport_image"]] if res.get("_viewport_image") else []) + [i for i in many if isinstance(i, str)]
    ext = ".jpg" if "jpeg" in str(res.get("_image_media_type") or "") else ".png"
    out = {k: v for k, v in res.items() if k not in ("_viewport_image", "_viewport_images", "_image_media_type")}
    if images:
        folder = _Context(None, 0).app_cache_dir() / "cli_captures"
        folder.mkdir(parents=True, exist_ok=True)
        out["images"] = []
        for i, b64 in enumerate(images):
            f = folder / ("%s_%d_%d%s" % (time.strftime("%Y%m%d_%H%M%S"), time.time_ns() % 1000000, i, ext))
            f.write_bytes(base64.b64decode(b64))
            out["images"].append(str(f))
    return out


def _instances():
    rows = []
    for port in registered_ports():
        info = BridgeClient(port=port).ping(timeout=2.0)
        reg = registration_for_port(port)
        rows.append({"app": "houdini", "port": port, "online": bool(info), "pid": reg.get("pid"), "houdini": reg.get("houdini", ""),
                     "hip": (info or {}).get("hip_path") or (info or {}).get("hip_name") or ""})
    import importlib
    for app in APPS[1:]:
        if _plugin_module(app) is None:
            continue
        for x in importlib.import_module("houdini_agent.plugins.%s.client" % app).discover(prune=False):
            rows.append(dict({"app": app, "online": True}, **{
                k: x[k] for k in ("port", "pid", "engine", "unity", "blender", "project", "file") if x.get(k)}))
    return rows


# ─────────────────────────── Skill ───────────────────────────

def _load_skills():
    from houdini_agent import skills
    with _quiet():
        skills._load_all()
    return skills


def _print_skills():
    for s in _load_skills().list_skills():
        print("%s\n    %s" % (s["name"], " ".join(str(s.get("description") or "").split())))


def _print_skill(name, resource):
    """整份打印（不分页）；没有这个 Skill 或文件时报错。"""
    skills = _load_skills()
    rec = skills._registry.get(name)
    if rec is None:
        print("错误：没有名为 %s 的 Skill（用 hagent skills 查看）" % name, file=sys.stderr)
        return 1
    if not resource:
        print((rec.get("body") or "").strip())
        files = skills._skillmd_resources(rec)
        if files:
            print("\n---\n参考文件（hagent skill %s <文件> 读取）：\n%s" % (name, "\n".join(files)))
        return 0
    base = rec["dir"]
    if resource.startswith("@"):                          # Skill 正文里引用别的 Skill 的写法：@<skill>/references/x.md
        other, _, resource = resource[1:].partition("/")
        base = (skills._registry.get(other) or {}).get("dir")
    f = (base / resource).resolve() if base else None
    if f is None or not f.is_relative_to(base.resolve()) or not f.is_file():
        print("错误：%s 里没有这个文件" % name, file=sys.stderr)
        return 1
    print(f.read_text(encoding="utf-8", errors="replace"))
    return 0


def _print_tools(name, app):
    with _quiet():
        tools = catalog(None if name else app)
    if name:
        fn = next((f for _a, f in tools if f["name"] == name), None)
        if fn is None:
            print("错误：没有名为 %s 的工具（用 hagent tools 查看）" % name, file=sys.stderr)
            return 1
        _print(fn)
        return 0
    for _a, f in tools:
        print("%-34s %s" % (f["name"], ((f.get("description") or "").strip().splitlines() or [""])[0][:100]))
    return 0


def run(a):
    """a：argparse 结果。返回退出码。"""
    if a.cmd == "instances":
        with _quiet():
            rows = _instances()
        _print(rows)
        return 0
    if a.cmd == "tools":
        return _print_tools(a.name, a.app)
    if a.cmd == "skills":
        _print_skills()
        return 0
    if a.cmd == "skill":
        return _print_skill(a.name, a.resource)
    try:
        if a.cmd == "context":
            _print(_client(a.port, a.timeout).request("scene_context", timeout=10.0))
            return 0
        if a.cmd == "tool":
            with _quiet():
                res = call_tool(a.name, _args_json(a.args), a.port, a.timeout)
        else:
            code = decode_input(Path(a.code[1:]).read_bytes()) if a.code.startswith("@") else a.code
            res = _client(a.port, a.timeout).execute_tool("execute_python", {"code": code})
        _print(_save_images(res))
        return 0 if not isinstance(res, dict) or res.get("success", True) else 2
    except (OSError, RuntimeError) as e:
        print("错误：%s" % e, file=sys.stderr)
        return 1
