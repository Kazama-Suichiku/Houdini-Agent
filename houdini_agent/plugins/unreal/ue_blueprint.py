# -*- coding: utf-8 -*-
"""UE 侧：蓝图节点图工具（在游戏线程执行，只依赖标准库 + unreal + 辅助插件的 HoudiniAgentBlueprintGraphLibrary）。

和材质工具同一套用法：按图路径（EventGraph、函数名、折叠图 EventGraph/Collapsed）寻址，节点按节点名；
批量编辑一次提交、失败整体撤回（整个蓝图的图和变量按 T3D 文本快照还原）；每轮第一次改一个蓝图前留检查点；
改完编译，编译错误定位到节点。
"""

from __future__ import annotations

import json
import time

import unreal

PAGE = 80                  # 一页最多给多少个节点
KEEP_CHECKPOINTS = 10      # 每个蓝图保留的检查点数
OUTLINE_STEPS = 25         # 执行流概要里每个事件最多走多少步
X_STEP = 320               # 没给坐标的新节点：放在上一个新节点右边这么远

_CHECKPOINTS = globals().get("_CHECKPOINTS") or {}   # 热重载时保留；蓝图路径 → [{"id", "turn", "time", "label", "snapshot"}]

_NO_HELPER = ("蓝图节点图工具需要 Houdini Agent 辅助插件 1.7 以上（ue_status 看是否已加载）。"
              "由 Agent 用 ue_setup(action='launch') 打开工程会自动带上；用户自己打开的 UE 需征得同意后 install_helper 并重启。")

EXEC_OUT = ("then", "Completed", "LoopBody", "True", "False", "Cast Failed", "CastFailed")


def _ok(result, **extra):
    out = {"success": True, "result": result}
    out.update(extra)
    return out


def _err(msg):
    return {"success": False, "error": msg}


def _lib():
    return getattr(unreal, "HoudiniAgentBlueprintGraphLibrary", None)


def _nodes_lib():
    return getattr(unreal, "HoudiniAgentBlueprintLibrary", None)


def _last_error():
    try:
        return unreal.HoudiniAgentLandscapeLibrary.get_last_error()
    except Exception:
        return "未知原因"


def _is_engine(path):
    return path.startswith("/Engine/") or path.startswith("/Script/")


def _blueprint(args):
    path = str(args.get("asset") or "").strip()
    if not path:
        return "需要 asset（蓝图资产路径，如 /Game/BP/BP_Door）"
    bp = unreal.load_asset(path)
    if bp is None:
        return "找不到资产 %s" % path
    if not isinstance(bp, unreal.Blueprint):
        return "%s 是 %s，不是蓝图" % (path, bp.get_class().get_name())
    return bp


def _graph_json(graph):
    text = _lib().describe_graph(graph)
    if not text:
        raise RuntimeError(_last_error())
    return json.loads(text)


def _find_graph(bp, path):
    g = _lib().find_graph(bp, str(path or ""))
    if g is None:
        raise ValueError(_last_error())
    return g


# ─────────────────────────── 读 ───────────────────────────

def _compact(n):
    """一个节点一行看懂：标题、指向（函数 / 变量 / 事件 / 宏）、执行流出口、数据输入来源、没连的输入默认值。"""
    out = {"name": n["name"], "title": n.get("title", "")}
    if n["class"] == "EdGraphNode_Comment":
        return {"name": n["name"], "comment_box": n.get("text", ""), "nodes": n.get("nodes") or []}
    for k in ("function", "variable", "event", "macro", "graph", "cast_to", "struct", "comment", "compiler"):
        if n.get(k):
            out[k] = n[k]
    for flag in ("disabled", "development_only", "ghost"):
        if n.get(flag):
            out[flag] = True
    exec_out, data_in, defaults, open_in = [], [], {}, []
    for p in n.get("pins") or []:
        name = p["name"]
        if p["type"] == "exec":
            if p["dir"] == "out" and p.get("links"):
                exec_out.append("%s→%s" % (name, ",".join(x.split(".")[0] for x in p["links"])))
            continue
        if p["dir"] == "in":
            if p.get("links"):
                data_in.append("%s←%s" % (name, ",".join(p["links"])))
            elif "default" in p:
                defaults[name] = p["default"]
            elif name != "self":
                open_in.append("%s:%s" % (name, p["type"]))
    if exec_out:
        out["exec"] = exec_out
    if data_in:
        out["in"] = data_in
    if defaults:
        out["defaults"] = defaults
    if open_in:
        out["open_inputs"] = open_in
    outs = ["%s:%s" % (p["name"], p["type"]) for p in n.get("pins") or [] if p["dir"] == "out" and p["type"] != "exec"]
    if outs:
        out["outputs"] = outs
    return out


def _outline(graph):
    """每个事件 / 函数入口沿执行流往下走：BeginPlay → Print String → Branch[True: …; False: …]。"""
    by = {n["name"]: n for n in graph["nodes"]}

    def exec_targets(n):
        return [(p.get("label") or p["name"], [x.split(".")[0] for x in p.get("links") or []])
                for p in n.get("pins") or [] if p["type"] == "exec" and p["dir"] == "out" and p.get("links")]

    def walk(name, seen, budget):
        parts = []
        while name and budget[0] > 0 and name in by:
            if name in seen:
                parts.append("↺" + by[name].get("title", name))
                break
            seen.add(name)
            budget[0] -= 1
            n = by[name]
            outs = exec_targets(n)
            label = n.get("title", name).replace("\n", " ")
            if len(outs) <= 1:
                parts.append(label)
                name = outs[0][1][0] if outs and outs[0][1] else None
                continue
            branches = ["%s: %s" % (pin, walk(t[0], seen, budget) if t else "") for pin, t in outs]
            parts.append("%s[%s]" % (label, "; ".join(branches)))
            break
        if budget[0] <= 0:
            parts.append("…")
        return " → ".join(parts)

    out = []
    for n in graph["nodes"]:
        if n.get("event") or n["class"] in ("FunctionEntry", "Tunnel"):
            if not exec_targets(n):
                if n.get("event"):
                    out.append("%s（没接任何节点）" % n.get("title"))
                continue
            out.append(walk(n["name"], set(), [OUTLINE_STEPS]))
    return out


def _unused(graph):
    """没接执行流的非纯节点、输出没人用的纯节点（多半是删了一半的残留）。"""
    used_out = set()
    for n in graph["nodes"]:
        for p in n.get("pins") or []:
            if p["dir"] == "in":
                used_out |= {x.split(".")[0] for x in p.get("links") or []}
    out = []
    for n in graph["nodes"]:
        if n["class"] in ("EdGraphNode_Comment", "FunctionEntry", "FunctionResult", "Tunnel", "Knot") or n.get("event"):
            continue
        pins = n.get("pins") or []
        exec_in = [p for p in pins if p["type"] == "exec" and p["dir"] == "in"]
        if exec_in:
            if not any(p.get("links") for p in exec_in):
                out.append(n["name"])
        elif pins and n["name"] not in used_out:
            out.append(n["name"])
    return out


def blueprint_graph(args, stop):
    """看蓝图：不给 graph 是全貌（图、变量、组件、各事件的执行流概要）；graph=路径 看那张图的节点；
    node=节点名 看单个节点全部信息；search=关键词 在所有图里找；selected=true 读用户在蓝图编辑器里选中的节点。"""
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args)
    if isinstance(bp, str):
        return _err(bp)
    overview = json.loads(lib.describe_blueprint(bp) or "{}")
    if args.get("selected"):
        sel = list(lib.get_selected_nodes(bp) or [])
        if not sel:
            return _ok({"blueprint": overview.get("blueprint"), "selected": [],
                        "note": "没有读到选中的节点：用户需要在这个蓝图的蓝图编辑器里选中节点"})
        groups = {}
        for item in sel:
            gpath, name = item.split("\t", 1)
            groups.setdefault(gpath, set()).add(name)
        out = {}
        for gpath, names in groups.items():
            g = _graph_json(_find_graph(bp, gpath))
            out[gpath] = [_compact(n) for n in g["nodes"] if n["name"] in names]
        return _ok({"blueprint": overview.get("blueprint"), "selected": out})

    query = str(args.get("search") or "").strip().lower()
    if query:
        words = query.split()
        hits = []
        for g in overview.get("graphs") or []:
            for n in _graph_json(_find_graph(bp, g["path"]))["nodes"]:
                text = " ".join([n["name"], n.get("title", ""), n.get("function", ""), n.get("variable", ""),
                                 n.get("event", ""), n.get("macro", ""), n.get("comment", ""), n.get("text", "")]
                                + [str(p.get("default", "")) for p in n.get("pins") or []]).lower()
                if all(w in text for w in words):
                    hits.append(dict(_compact(n), graph=g["path"]))
        return _ok({"blueprint": overview.get("blueprint"), "matches": hits[:PAGE], "match_count": len(hits)})

    gpath = str(args.get("graph") or "").strip()
    node_name = str(args.get("node") or "").strip()
    if node_name:
        graph = _find_graph(bp, gpath or "EventGraph")
        node = lib.find_node(graph, node_name)
        if node is None:
            return _err(_last_error())
        return _ok({"graph": lib.graph_path(graph), "node": json.loads(lib.describe_node(node))})

    if not gpath:
        out = {k: overview.get(k) for k in ("blueprint", "parent", "status", "variables", "components", "interfaces")}
        out["graphs"] = overview.get("graphs")
        flows = {}
        for g in overview.get("graphs") or []:
            if g["kind"] in ("event", "function", "collapsed", "macro") and g["nodes"]:
                lines = _outline(_graph_json(_find_graph(bp, g["path"])))
                if lines:
                    flows[g["path"]] = lines
        out["flows"] = flows
        if _is_engine(overview.get("blueprint", "")):
            out["note"] = "引擎自带资产：只读参考，不要改"
        out["next"] = "graph=图路径 看节点和连线；node=节点名 看单个节点；ue_blueprint_edit 改"
        return _ok(out)

    try:
        graph = _find_graph(bp, gpath)
    except ValueError as e:
        return _err(str(e))
    g = _graph_json(graph)
    nodes = g["nodes"]
    offset = max(0, int(args.get("offset") or 0))
    limit = max(1, min(int(args.get("limit") or PAGE), 200))
    out = {"blueprint": overview.get("blueprint"), "graph": g["graph"], "node_count": len(nodes),
           "flows": _outline(g), "nodes": [_compact(n) for n in nodes[offset:offset + limit]]}
    unused = _unused(g)
    if unused:
        out["unused_nodes"] = unused
    if offset + limit < len(nodes):
        out["more"] = "还有 %d 个节点：offset=%d 看下一页，或用 search 缩小范围" % (len(nodes) - offset - limit, offset + limit)
    if len(nodes) > 60 and not any(n.get("graph") for n in nodes):
        out["hint"] = ("这张图平铺了 %d 个节点：理解后可以用 ue_blueprint_edit 的 collapse（to=function）把独立功能收成函数，"
                       "复杂逻辑考虑放进 C++（run_skill('ue-cpp')）" % len(nodes))
    return _ok(out)


# ─────────────────────────── 检查点 ───────────────────────────

def _checkpoint(bp, turn, label, snap=None):
    key = bp.get_path_name()
    items = _CHECKPOINTS.setdefault(key, [])
    if turn and any(c["turn"] == turn for c in items):
        return None
    snap = snap or _lib().snapshot_graphs(bp)
    if not snap:
        return None
    cid = "%s-%d" % (time.strftime("%H%M%S"), len(items) + 1)
    items.append({"id": cid, "turn": turn, "time": time.time(), "label": label, "snapshot": snap})
    del items[:-KEEP_CHECKPOINTS]
    return cid


def _compile(bp):
    rep = json.loads(_lib().compile_report(bp) or "{}")
    return rep


# ─────────────────────────── 写：批量操作 ───────────────────────────

_EVENT_ALIASES = {"beginplay": "ReceiveBeginPlay", "tick": "ReceiveTick", "endplay": "ReceiveEndPlay",
                  "destroyed": "ReceiveDestroyed", "actorbeginoverlap": "ReceiveActorBeginOverlap",
                  "actorendoverlap": "ReceiveActorEndOverlap", "hit": "ReceiveHit", "anydamage": "ReceiveAnyDamage",
                  "construct": "Construct", "initialize": "OnInitialized"}

_NODE_CLASSES = {"branch": "K2Node_IfThenElse", "sequence": "K2Node_ExecutionSequence", "select": "K2Node_Select",
                 "make_array": "K2Node_MakeArray", "self": "K2Node_Self", "reroute": "K2Node_Knot",
                 "spawn_actor": "K2Node_SpawnActorFromClass"}


def _node_class(name):
    name = str(name or "")
    for cand in (name, "K2Node_" + name):
        cls = (unreal.load_class(None, "/Script/BlueprintGraph." + cand) or unreal.load_class(None, "/Script/UnrealEd." + cand)
               or unreal.load_class(None, "/Script/UMGEditor." + cand))
        if cls is not None:
            return cls
    raise ValueError("没有节点类 %s（用 ue_blueprint_node_types 按标题找，再用 add_type）" % name)


def _owner_class(name):
    """'KismetSystemLibrary' / 'Actor' / '/Script/Engine.Actor' / '/Game/BP/BP_X.BP_X_C' → 类。"""
    name = str(name or "").strip()
    if name.startswith("/"):
        cls = unreal.load_class(None, name)
        if cls is None:
            bp = unreal.load_asset(name.split(".")[0])
            cls = bp.generated_class() if isinstance(bp, unreal.Blueprint) else None
        return cls
    py = getattr(unreal, name, None)
    if py is not None and hasattr(py, "static_class"):
        return py.static_class()
    for pkg in ("Engine", "UMG", "AIModule", "Niagara", "CoreUObject", "GameplayTags", "EnhancedInput"):
        cls = unreal.load_class(None, "/Script/%s.%s" % (pkg, name))
        if cls is not None:
            return cls
    return None


def _json_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
        return "%s,%s,%s" % tuple(float(v) for v in value)
    return str(value)


class _Editor:
    def __init__(self, bp, graph):
        self.bp = bp
        self.graph = graph
        self.lib = _lib()
        self.nodes = _nodes_lib()
        self.ids = {}
        self.cursor = None          # 上一个新节点的位置

    # 定位
    def node(self, ref, graph=None):
        ref = str(ref or "").strip()
        if not ref:
            raise ValueError("缺少节点（节点名或本次新建时给的 id）")
        if ref in self.ids:
            return self.ids[ref]
        n = self.lib.find_node(graph or self.graph, ref)
        if n is None:
            raise ValueError(_last_error())
        return n

    def pin(self, ref):
        """'节点.口'（口名用内部名或显示名）。"""
        ref = str(ref or "")
        if "." not in ref:
            raise ValueError("口要写成 节点.口，如 K2Node_CallFunction_0.then、print.InString")
        node, pin = ref.split(".", 1)
        return self.node(node), pin

    def pos(self, op):
        if "x" in op or "y" in op:
            p = unreal.Vector2D(float(op.get("x", 0)), float(op.get("y", 0)))
        elif self.cursor is not None:
            p = unreal.Vector2D(self.cursor.x + X_STEP, self.cursor.y)
        else:
            p = unreal.Vector2D(0.0, 0.0)
        self.cursor = p
        return p

    def done(self, op, node):
        if node is None:
            raise ValueError(_last_error())
        if op.get("id"):
            self.ids[str(op["id"])] = node
        return node.get_name()

    def apply(self, op):
        kind = str(op.get("op") or "").lower()
        lib, nodes = self.lib, self.nodes
        if kind == "add_var":
            if not lib.add_variable(self.bp, str(op.get("name") or ""), str(op.get("type") or ""),
                                    _json_text(op.get("default", "")) if op.get("default") is not None else "",
                                    bool(op.get("instance_editable")), str(op.get("category") or "")):
                raise ValueError(_last_error())
            return "variable " + str(op.get("name"))
        if kind == "event":
            name = str(op.get("name") or "")
            name = _EVENT_ALIASES.get(name.lower().replace("_", "").replace(" ", ""), name)
            return self.done(op, nodes.add_event_node(self.bp, self.graph, name, self.pos(op)))
        if kind == "call":
            fn = str(op.get("function") or "")
            owner, _, fname = fn.rpartition(".")
            cls = None
            if owner and owner.lower() != "self":
                cls = _owner_class(owner)
                if cls is None:
                    raise ValueError("找不到类 %s（写 C++ 类名如 KismetSystemLibrary、Actor，或 /Script/模块.类、蓝图路径）" % owner)
            node = nodes.add_function_call_node(self.graph, cls, fname, self.pos(op))
            name = self.done(op, node)
            self._defaults(node, op.get("defaults"))
            return name
        if kind in ("get", "set"):
            return self.done(op, nodes.add_variable_node(self.graph, str(op.get("variable") or ""), kind == "set", self.pos(op)))
        if kind == "delay":
            node = nodes.add_function_call_node(self.graph, _owner_class("KismetSystemLibrary"), "Delay", self.pos(op))
            name = self.done(op, node)
            self._defaults(node, {"Duration": op.get("seconds", 1.0)})
            return name
        if kind in _NODE_CLASSES:
            node = lib.add_node_of_class(self.graph, _node_class(_NODE_CLASSES[kind]), {}, self.pos(op))
            return self.done(op, node)
        if kind == "cast":
            cls = _owner_class(op.get("to"))
            if cls is None:
                raise ValueError("找不到类 %s" % op.get("to"))
            props = {"TargetType": cls.get_path_name()}
            if op.get("pure"):
                props["bIsPureCast"] = "True"
            return self.done(op, lib.add_node_of_class(self.graph, _node_class("K2Node_DynamicCast"), props, self.pos(op)))
        if kind in ("make_struct", "break_struct"):
            struct = str(op.get("struct") or "")
            path = struct if struct.startswith("/") else "/Script/CoreUObject." + struct
            if unreal.load_object(None, path) is None and not struct.startswith("/"):
                path = "/Script/Engine." + struct
            cls = _node_class("K2Node_MakeStruct" if kind == "make_struct" else "K2Node_BreakStruct")
            return self.done(op, lib.add_node_of_class(self.graph, cls, {"StructType": path}, self.pos(op)))
        if kind == "switch":
            on = str(op.get("on") or "int").lower()
            if on in ("int", "integer"):
                return self.done(op, lib.add_node_of_class(self.graph, _node_class("K2Node_SwitchInteger"), {}, self.pos(op)))
            if on == "string":
                return self.done(op, lib.add_node_of_class(self.graph, _node_class("K2Node_SwitchString"), {}, self.pos(op)))
            if on == "name":
                return self.done(op, lib.add_node_of_class(self.graph, _node_class("K2Node_SwitchName"), {}, self.pos(op)))
            return self.done(op, lib.add_node_of_class(self.graph, _node_class("K2Node_SwitchEnum"), {"Enum": str(op["on"])}, self.pos(op)))
        if kind == "macro":
            return self.done(op, lib.add_macro_node(self.graph, str(op.get("name") or ""), str(op.get("library") or ""), self.pos(op)))
        if kind == "node":
            props = {k: _json_text(v) for k, v in (op.get("props") or {}).items()}
            return self.done(op, lib.add_node_of_class(self.graph, _node_class(op.get("class")), props, self.pos(op)))
        if kind == "add_type":
            return self.done(op, lib.add_node_by_type_id(self.graph, str(op.get("type_id") or ""), self.pos(op)))
        if kind == "connect":
            a, ap = self.pin(op.get("from"))
            b, bp = self.pin(op.get("to"))
            if not nodes.connect_pins(a, ap, b, bp):
                raise ValueError(_last_error())
            return "%s.%s → %s.%s" % (a.get_name(), ap, b.get_name(), bp)
        if kind == "disconnect":
            if op.get("to"):
                a, ap = self.pin(op.get("from"))
                b, bp = self.pin(op.get("to"))
                if not lib.break_link(a, ap, b, bp):
                    raise ValueError(_last_error())
                return "%s.%s ✕ %s.%s" % (a.get_name(), ap, b.get_name(), bp)
            a, ap = self.pin(op.get("pin") or op.get("from"))
            if not nodes.break_pin_links(a, ap):
                raise ValueError(_last_error())
            return "%s.%s ✕" % (a.get_name(), ap)
        if kind == "default":
            a, ap = self.pin(op.get("pin"))
            if not nodes.set_pin_default(a, ap, _json_text(op.get("value", ""))):
                raise ValueError(_last_error())
            return "%s.%s = %s" % (a.get_name(), ap, op.get("value"))
        if kind == "set_prop":
            node = self.node(op.get("node"))
            for k, v in (op.get("props") or {}).items():
                if not nodes.set_node_property(node, k, _json_text(v)):
                    raise ValueError(_last_error())
            return node.get_name()
        if kind == "delete":
            node = self.node(op.get("node"))
            name = node.get_name()
            if not nodes.remove_node(node):
                raise ValueError("%s 删不掉（%s）" % (name, _last_error()))
            return name
        if kind == "move":
            node = self.node(op.get("node"))
            lib.move_node(node, int(op.get("x", 0)), int(op.get("y", 0)))
            return node.get_name()
        if kind == "comment":
            ns = [self.node(n) for n in op.get("nodes") or []]
            node = lib.add_comment(self.graph, str(op.get("text") or ""), ns, int(op.get("x", 0)), int(op.get("y", 0)),
                                   int(op.get("w", 400)), int(op.get("h", 300)))
            return self.done(op, node)
        if kind == "collapse":
            ns = [self.node(n) for n in op.get("nodes") or []]
            to = str(op.get("to") or "function").lower()
            node = lib.collapse_nodes(self.bp, self.graph, ns, str(op.get("name") or ""), to == "function")
            return self.done(op, node)
        raise ValueError("不认识的操作 %r（add_var / event / call / get / set / branch / sequence / select / switch / "
                         "macro / cast / make_struct / break_struct / delay / make_array / self / reroute / spawn_actor / "
                         "node / add_type / connect / disconnect / default / set_prop / delete / move / comment / collapse）" % kind)

    def _defaults(self, node, values):
        for pin, value in (values or {}).items():
            if not self.nodes.set_pin_default(node, pin, _json_text(value)):
                raise ValueError(_last_error())


def blueprint_edit(args, stop):
    """一次提交一批蓝图图操作；任何一步失败整体撤回。改完编译，返回编译错误（定位到图和节点）；save=true 且没错误时保存。"""
    lib = _lib()
    if lib is None or _nodes_lib() is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args)
    if isinstance(bp, str):
        return _err(bp)
    path = bp.get_path_name()
    if _is_engine(path):
        return _err("%s 是引擎自带资产，不改" % path)
    ops = list(args.get("ops") or [])
    if not ops:
        return _err("需要 ops（操作列表）")
    try:
        graph = _find_graph(bp, str(args.get("graph") or ""))
    except ValueError as e:
        return _err(str(e))
    before = lib.snapshot_graphs(bp)
    if not before:
        return _err("拍快照失败：%s" % _last_error())
    ed = _Editor(bp, graph)
    done = []

    def rollback():
        if not lib.restore_graphs(bp, before):
            return "（撤回也失败了：%s，用 ue_blueprint_restore 回到检查点）" % _last_error()
        _compile(bp)
        return ""

    for i, op in enumerate(ops):
        if stop.is_set():
            return _err("用户停止：本次的 %d 个操作已全部撤回%s" % (len(ops), rollback()))
        try:
            if op.get("graph"):                      # 单个操作换图（如往函数图里加节点）
                ed.graph = _find_graph(bp, op["graph"])
            done.append(ed.apply(op))
        except Exception as e:
            return _err("第 %d 个操作（%s）失败：%s。本次全部撤回，蓝图没有变化%s" % (i + 1, op.get("op"), e, rollback()))
    cid = _checkpoint(bp, str(args.get("_turn") or ""), "ue_blueprint_edit 之前", before)
    rep = _compile(bp)
    out = {"applied": done, "created": {k: v.get_name() for k, v in ed.ids.items()},
           "compiled": rep.get("ok", False)}
    errors = [m for m in rep.get("nodes") or []] + [m for m in rep.get("messages") or [] if m.get("severity") == "error"]
    if rep.get("nodes"):
        out["node_messages"] = rep["nodes"][:30]
    msgs = [m["text"] for m in rep.get("messages") or []]
    if msgs:
        out["messages"] = msgs[:20]
    g = _graph_json(ed.graph)
    out["graph"] = g["graph"]
    out["flows"] = _outline(g)
    unused = _unused(g)
    if unused:
        out["unused_nodes"] = unused
    if cid:
        out["checkpoint"] = cid
    if args.get("save"):
        if not rep.get("ok"):
            out["saved"] = False
            out["note"] = "有编译错误，没有保存"
        else:
            out["saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(bp, False))
    else:
        out["saved"] = False
    if errors and not rep.get("ok"):
        out["fix"] = "按 node_messages 里的节点修（ue_blueprint_graph node=节点名 看口和类型），或 ue_blueprint_restore 回到检查点"
    return _ok(out)


def blueprint_restore(args, stop):
    """列出 / 回滚蓝图的检查点（图和变量）。回滚前先把当前状态再存一个检查点。"""
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args)
    if isinstance(bp, str):
        return _err(bp)
    items = _CHECKPOINTS.get(bp.get_path_name()) or []
    cid = str(args.get("checkpoint") or "").strip()
    if not cid:
        return _ok({"blueprint": bp.get_path_name(), "checkpoints": [
            {"id": c["id"], "label": c["label"], "age_s": int(time.time() - c["time"])} for c in reversed(items)],
            "note": "检查点在 UE 内存里，UE 重启后清空；只含图和变量，不含组件和类设置"})
    target = next((c for c in items if c["id"] == cid), None)
    if target is None:
        return _err("没有检查点 %s（不传 checkpoint 列出全部）" % cid)
    keep = _checkpoint(bp, "", "回滚到 %s 之前" % cid)
    if not lib.restore_graphs(bp, target["snapshot"]):
        return _err("回滚失败：%s" % _last_error())
    rep = _compile(bp)
    out = {"blueprint": bp.get_path_name(), "restored": cid, "compiled": rep.get("ok", False), "saved": False,
           "note": "已回滚但没有保存；确认后用 ue_save 或 ue_blueprint_edit(save=true) 保存"}
    if keep:
        out["undo_checkpoint"] = keep
    return _ok(out)


def blueprint_node_types(args, stop):
    """按关键词找节点类型（就是蓝图右键菜单里的那些：函数调用、变量、事件、流程控制、转换…）。"""
    lib = _lib()
    if lib is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args)
    if isinstance(bp, str):
        return _err(bp)
    query = str(args.get("query") or "").strip()
    if not query:
        return _err("需要 query（关键词，如 'print string'、'set timer'、'for each'、'line trace'）")
    try:
        graph = _find_graph(bp, str(args.get("graph") or ""))
    except ValueError as e:
        return _err(str(e))
    text = lib.search_node_types(graph, query, int(args.get("limit") or 20))
    if not text:
        return _err(_last_error())
    res = json.loads(text)
    for t in res.get("types") or []:
        t["use"] = ({"op": "call", "function": t["call"]} if t.get("call")
                    else {"op": "get", "variable": t["variable"]} if t.get("variable") and t.get("node_class") == "VariableGet"
                    else {"op": "set", "variable": t["variable"]} if t.get("variable") and t.get("node_class") == "VariableSet"
                    else {"op": "add_type", "type_id": t["id"]})
    res["graph"] = lib.graph_path(graph)
    return _ok(res)


TOOLS = {"blueprint_graph": blueprint_graph, "blueprint_edit": blueprint_edit,
         "blueprint_restore": blueprint_restore, "blueprint_node_types": blueprint_node_types}
