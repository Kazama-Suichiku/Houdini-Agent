# -*- coding: utf-8 -*-
"""UE 侧：材质节点图工具（在游戏线程执行，只依赖标准库 + unreal + 辅助插件的 HoudiniAgentMaterialLibrary）。

对照 Houdini 的节点网络工具：材质函数 = subnet（层级），按节点名寻址，path 逐层进入函数调用节点；
批量编辑一次提交、失败整体撤回；每轮第一次改一个材质前自动留检查点；改完自动重编、读编译错误、自检。
"""

from __future__ import annotations

import json
import time

import unreal

MEL = getattr(unreal, "MaterialEditingLibrary", None)   # 测试里的 unreal 桩模块没有它
NODE_PREFIX = "MaterialExpression"
PAGE = 80                    # 一页最多给多少个节点
SUGGEST_FUNCTIONS_AT = 60    # 平铺节点超过这个数、又没有函数分层时，提示收成材质函数
KEEP_CHECKPOINTS = 10        # 每个资产保留的检查点数

_CHECKPOINTS = globals().get("_CHECKPOINTS") or {}   # 热重载时保留；资产路径 → [{"id", "turn", "time", "label", "snapshot"}]（UE 进程内存里，重启即清空）


def _ok(result, **extra):
    out = {"success": True, "result": result}
    out.update(extra)
    return out


def _err(msg):
    return {"success": False, "error": msg}


def _lib():
    return getattr(unreal, "HoudiniAgentMaterialLibrary", None)


def _last_error():
    try:
        return unreal.HoudiniAgentLandscapeLibrary.get_last_error()
    except Exception:
        return "未知原因"


_NO_HELPER = ("材质节点图工具需要 Houdini Agent 辅助插件 1.6 以上（ue_status 看是否已加载）。"
              "由 Agent 用 ue_setup(action='launch') 打开工程会自动带上；用户自己打开的 UE 需征得同意后 install_helper 并重启。")


def _short(cls_name):
    return cls_name[len(NODE_PREFIX):] if cls_name.startswith(NODE_PREFIX) else cls_name


# ─────────────────────────── 定位：资产 → （逐层进入函数）→ 材质 / 材质函数 ───────────────────────────

def _resolve(args):
    """返回 (owner, 层级说明列表) 或 错误文本。asset 可以是材质、材质函数；材质实例给出父材质的提示。"""
    path = str(args.get("asset") or "").strip()
    if not path:
        return "需要 asset（材质或材质函数的资产路径）"
    owner = unreal.load_asset(path)
    if owner is None:
        return "找不到资产 %s" % path
    if isinstance(owner, unreal.MaterialInstance):
        parent = owner.get_editor_property("parent")
        return ("%s 是材质实例，没有节点图；节点图在父材质 %s（实例只改参数：用 ue_execute_python + "
                "MaterialEditingLibrary.set_material_instance_*_parameter_value）" % (path, parent.get_path_name() if parent else "?"))
    if not isinstance(owner, (unreal.Material, unreal.MaterialFunction)):
        return "%s 是 %s，不是材质或材质函数" % (path, owner.get_class().get_name())
    trail = [owner.get_path_name()]
    for seg in [s for s in str(args.get("path") or "").split("/") if s.strip()]:
        node = _lib().find_node(owner, seg.strip())
        if node is None:
            return "在 %s 里找不到节点 %s" % (owner.get_name(), seg)
        if not isinstance(node, unreal.MaterialExpressionMaterialFunctionCall):
            return "%s 不是材质函数调用节点，进不去" % seg
        fn = node.get_editor_property("material_function")
        if fn is None:
            return "%s 没有指定材质函数" % seg
        owner = fn
        trail.append("%s → %s" % (seg, fn.get_path_name()))
    return owner, trail


def _graph(owner):
    text = _lib().describe_graph(owner)
    if not text:
        raise RuntimeError(_last_error())
    return json.loads(text)


def _is_engine(obj_path):
    return obj_path.startswith("/Engine/") or obj_path.startswith("/Script/")


def _referencers(owner):
    """引用这个资产的材质 / 材质函数（改材质函数会影响它们）。"""
    try:
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        pkg = owner.get_outermost().get_name()
        opts = unreal.AssetRegistryDependencyOptions(include_soft_package_references=False, include_hard_package_references=True,
                                                     include_searchable_names=False, include_soft_management_references=False,
                                                     include_hard_management_references=False)
        return [str(p) for p in (reg.get_referencers(pkg, opts) or [])]
    except Exception:
        return []


# ─────────────────────────── 读：概览 / 单节点 / 选中 / 搜索 ───────────────────────────

DEFAULT_PIN = "(default)"     # 没有名字的输入口（FunctionOutput、单输入节点）；connect 时 to_input 写它或 ""


def _pin(name):
    return DEFAULT_PIN if name in (None, "", "None") else name


def _compact(node):
    """一行看懂一个节点：类名、标题、非空属性、已连的输入（输入口 ← 来源节点.输出口）、没连的输入口。"""
    props = {k: v for k, v in (node.get("props") or {}).items() if v not in ("", "None", "()", "False", "0", "0.000000")}
    links, open_pins = [], []
    for i in node.get("inputs") or []:
        if i.get("from"):
            src = i["from"] + ("." + i["from_output"] if i.get("from_output") else "")
            links.append("%s←%s" % (_pin(i.get("input")), src))
        else:
            open_pins.append(_pin(i.get("input")))
    out = {"name": node["name"], "class": _short(node["class"]), "caption": node.get("caption", "")}
    if node.get("function"):
        out["function"] = node["function"]
        out["engine_function"] = _is_engine(node["function"])
    if props:
        out["props"] = props
    if links:
        out["in"] = links
    if open_pins:
        out["open_inputs"] = open_pins
    if node.get("outputs"):
        out["outputs"] = node["outputs"]
    if node.get("desc"):
        out["desc"] = node["desc"]
    return out


def _reachable(graph):
    """从材质输出 / 函数输出往回能走到的节点名。"""
    by_name = {n["name"]: n for n in graph["nodes"]}
    todo = [o["from"] for o in graph.get("outputs") or []]
    todo += [n["name"] for n in graph["nodes"] if n["class"] in ("MaterialExpressionFunctionOutput",)]
    seen = set()
    while todo:
        name = todo.pop()
        if name in seen or name not in by_name:
            continue
        seen.add(name)
        todo += [i["from"] for i in by_name[name].get("inputs") or [] if i.get("from")]
    # 具名重路由：用到的 usage 让对应的 declaration 也算用上（按标题匹配）
    used = {by_name[n].get("caption") for n in seen if "NamedRerouteUsage" in by_name[n]["class"]}
    for n in graph["nodes"]:
        if "NamedRerouteDeclaration" in n["class"] and n.get("caption") in used and n["name"] not in seen:
            seen.add(n["name"])
            todo = [i["from"] for i in n.get("inputs") or [] if i.get("from")]
            while todo:
                name = todo.pop()
                if name in seen or name not in by_name:
                    continue
                seen.add(name)
                todo += [i["from"] for i in by_name[name].get("inputs") or [] if i.get("from")]
    return seen


def _check(graph):
    """自检：没接到输出的孤立节点、其中的参数节点（等于没用的参数）。"""
    reach = _reachable(graph)
    orphans = [n for n in graph["nodes"] if n["name"] not in reach and n["class"] != "MaterialExpressionFunctionInput"]
    params = [n["name"] for n in orphans if "Parameter" in n["class"]]
    return {"orphans": [n["name"] for n in orphans], "unused_parameters": params}


def material_graph(args, stop):
    """看材质 / 材质函数的节点图。默认概览（大图分页）；node=看单个节点完整信息；selected=用户在材质编辑器里选中的；
    search=按文本找节点；path=逐层进入函数调用节点（材质函数相当于 subnet）。"""
    if _lib() is None:
        return _err(_NO_HELPER)
    r = _resolve(args)
    if isinstance(r, str):
        return _err(r)
    owner, trail = r
    lib = _lib()
    node_name = str(args.get("node") or "").strip()
    if node_name:
        text = lib.describe_node(owner, node_name)
        if not text:
            return _err(_last_error())
        return _ok({"where": trail, "node": json.loads(text)})
    graph = _graph(owner)
    nodes = graph["nodes"]
    out = {"where": trail, "asset": graph["asset"], "kind": graph["kind"], "node_count": len(nodes)}
    for k in ("settings", "outputs", "description"):
        if graph.get(k):
            out[k] = graph[k]
    if _is_engine(graph["asset"]):
        out["note"] = "引擎自带资产：只读参考，不要改（改了会影响所有工程）"

    if args.get("selected"):
        if not isinstance(owner, unreal.Material):
            return _err("selected 只支持材质（材质函数在编辑器里的选中读不到）")
        sel = {e.get_name() for e in (MEL.get_material_selected_nodes(owner) or [])}
        if not sel:
            return _ok(dict(out, selected=[], note="没有读到选中的节点：用户需要在这个材质的材质编辑器里选中节点"))
        out["selected"] = [_compact(n) for n in nodes if n["name"] in sel]
        return _ok(out)

    query = str(args.get("search") or "").strip().lower()
    if query:
        words = query.split()

        def text_of(n):
            return " ".join([n["name"], n["class"], n.get("caption", ""), n.get("desc", ""), n.get("function", "")]
                            + ["%s=%s" % kv for kv in (n.get("props") or {}).items()]).lower()
        hits = [n for n in nodes if all(w in text_of(n) for w in words)]
        out["matches"] = [_compact(n) for n in hits[:PAGE]]
        out["match_count"] = len(hits)
        return _ok(out)

    calls = [n for n in nodes if n["class"] == "MaterialExpressionMaterialFunctionCall"]
    out["functions"] = [{"node": n["name"], "function": n.get("function", ""), "engine": _is_engine(n.get("function", "")),
                         "inputs": [_pin(i.get("input")) for i in n.get("inputs") or []], "outputs": n.get("outputs") or []}
                        for n in calls]
    out["parameters"] = _parameters(owner, nodes)
    if graph.get("comments"):
        out["comments"] = [{"name": c["name"], "text": c["text"], "nodes": len(c.get("nodes") or [])} for c in graph["comments"]]
    out.update(_check(graph))
    offset = max(0, int(args.get("offset") or 0))
    limit = max(1, min(int(args.get("limit") or PAGE), 200))
    page = nodes[offset:offset + limit]
    out["nodes"] = [_compact(n) for n in page]
    if offset + limit < len(nodes):
        out["more"] = "还有 %d 个节点：offset=%d 看下一页，或用 search / 进入函数（path）缩小范围" % (len(nodes) - offset - limit, offset + limit)
    if len(nodes) - len(calls) > SUGGEST_FUNCTIONS_AT and len(calls) < 2:
        out["hint"] = ("这个图平铺了 %d 个节点、几乎没有用材质函数分层。理解后可以把独立的功能块（如雪、湿润、细节法线）"
                       "用 ue_material_edit 的 collapse 收成材质函数，再在主图里调用" % len(nodes))
    return _ok(out)


# ─────────────────────────── 检查点 ───────────────────────────

def _checkpoint(owner, turn, label, snap=None):
    """登记一个检查点（snap = 改之前的快照，不给就现拍一份）。每轮（turn）每个资产只留第一次；返回检查点 id。"""
    key = owner.get_path_name()
    items = _CHECKPOINTS.setdefault(key, [])
    if turn and any(c["turn"] == turn for c in items):
        return None
    snap = snap or _lib().snapshot(owner)
    if snap is None:
        return None
    cid = "%s-%d" % (time.strftime("%H%M%S"), len(items) + 1)
    items.append({"id": cid, "turn": turn, "time": time.time(), "label": label, "snapshot": snap})
    del items[:-KEEP_CHECKPOINTS]
    return cid


def _refresh(owner):
    """改完：材质重编；材质函数更新（连带重编用到它的材质）。"""
    if isinstance(owner, unreal.Material):
        MEL.recompile_material(owner)
    else:
        MEL.update_material_function(owner, None)


def _compile_report(owner):
    """编译错误：材质直接读；材质函数读几个用到它的材质的。"""
    lib = _lib()
    if isinstance(owner, unreal.Material):
        return {owner.get_path_name(): list(lib.get_compile_errors(owner))}
    report = {}
    for pkg in _referencers(owner)[:5]:
        m = unreal.load_asset(pkg)
        if isinstance(m, unreal.Material):
            report[m.get_path_name()] = list(lib.get_compile_errors(m))
    return report


def _parameters(owner, nodes):
    """参数名：材质连同它调用的材质函数里的（收进函数的参数仍是这个材质的参数）；材质函数只看自己的节点。"""
    names = {(n.get("props") or {}).get("ParameterName", "") for n in nodes if "Parameter" in n["class"]}
    if isinstance(owner, unreal.Material):
        for getter in ("get_scalar_parameter_names", "get_vector_parameter_names", "get_texture_parameter_names",
                       "get_static_switch_parameter_names"):
            try:
                names |= {str(x) for x in getattr(MEL, getter)(owner)}
            except Exception:
                pass
    return sorted(names - {"", "None"})


def _stats(owner):
    """指令数 / 采样器数；没编译出来（无 GPU 的编辑器、编译失败）时是 0，不返回。"""
    if not isinstance(owner, unreal.Material):
        return None
    try:
        s = MEL.get_statistics(owner)
        if s.num_pixel_shader_instructions <= 0:
            return None
        return {"pixel_instructions": s.num_pixel_shader_instructions, "vertex_instructions": s.num_vertex_shader_instructions,
                "samplers": s.num_samplers, "texture_samples_ps": s.num_pixel_texture_samples}
    except Exception:
        return None


# ─────────────────────────── 写：批量操作 ───────────────────────────

_PROPERTY_ALIASES = {"basecolor": "MP_BASE_COLOR", "metallic": "MP_METALLIC", "specular": "MP_SPECULAR",
                     "roughness": "MP_ROUGHNESS", "anisotropy": "MP_ANISOTROPY", "emissive": "MP_EMISSIVE_COLOR",
                     "emissivecolor": "MP_EMISSIVE_COLOR", "opacity": "MP_OPACITY", "opacitymask": "MP_OPACITY_MASK",
                     "normal": "MP_NORMAL", "tangent": "MP_TANGENT", "worldpositionoffset": "MP_WORLD_POSITION_OFFSET",
                     "wpo": "MP_WORLD_POSITION_OFFSET", "subsurfacecolor": "MP_SUBSURFACE_COLOR",
                     "ambientocclusion": "MP_AMBIENT_OCCLUSION", "ao": "MP_AMBIENT_OCCLUSION", "refraction": "MP_REFRACTION",
                     "pixeldepthoffset": "MP_PIXEL_DEPTH_OFFSET", "shadingmodel": "MP_SHADING_MODEL",
                     "materialattributes": "MP_MATERIAL_ATTRIBUTES", "displacement": "MP_DISPLACEMENT",
                     "frontmaterial": "MP_FRONT_MATERIAL", "customdata0": "MP_CUSTOM_DATA0", "customdata1": "MP_CUSTOM_DATA1"}


def _material_property(name):
    key = str(name or "").replace("_", "").replace(" ", "").lower()
    enum_name = _PROPERTY_ALIASES.get(key) or ("MP_" + str(name).upper() if not str(name).upper().startswith("MP_") else str(name).upper())
    prop = getattr(unreal.MaterialProperty, enum_name, None)
    if prop is None:
        raise ValueError("不认识的材质输出 %s（如 BaseColor、Normal、Roughness、EmissiveColor、Opacity、WorldPositionOffset）" % name)
    return prop


def _prop_text(value):
    """JSON 值 → UE 文本：字符串原样，布尔 True/False，数字原样；结构体请直接写 UE 文本，如 (R=1,G=0,B=0,A=1)。"""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return repr(float(value)) if isinstance(value, float) else str(value)
    if isinstance(value, str):
        return value
    raise ValueError("属性值 %r 要写成 UE 文本（ue_material_graph 的 node 详情里 value 的写法），如 \"(R=1,G=0.5,B=0,A=1)\"" % (value,))


class _Editor:
    def __init__(self, owner):
        self.owner = owner
        self.lib = _lib()
        self.is_material = isinstance(owner, unreal.Material)
        self.ids = {}            # 本次调用里 add / call / copy / collapse / comment 的临时 id → 节点
        self.new_functions = []  # collapse 新建的材质函数（保存时一起存）

    def node(self, ref):
        ref = str(ref or "").strip()
        if not ref:
            raise ValueError("缺少节点（节点名或本次新建时给的 id）")
        if ref in self.ids:
            return self.ids[ref]
        n = self.lib.find_node(self.owner, ref)
        if n is None:
            raise ValueError("找不到节点 %s（%s）" % (ref, _last_error()))
        return n

    def _create(self, cls, x, y):
        if self.is_material:
            return MEL.create_material_expression(self.owner, cls, int(x), int(y))
        return MEL.create_material_expression_in_function(self.owner, cls, int(x), int(y))

    def _set_props(self, node, props):
        for k, v in (props or {}).items():
            if not self.lib.set_node_property(node, k, _prop_text(v)):
                raise ValueError("设置 %s.%s 失败：%s" % (node.get_name(), k, _last_error()))

    def _register(self, op, node):
        if op.get("id"):
            self.ids[str(op["id"])] = node
        return node.get_name()

    def apply(self, op):
        kind = str(op.get("op") or "").lower()
        if kind == "add":
            cls_name = str(op.get("class") or "")
            cls = getattr(unreal, cls_name, None) or getattr(unreal, NODE_PREFIX + cls_name, None)
            if cls is None or not issubclass(cls, unreal.MaterialExpression):
                raise ValueError("没有节点类型 %s（用 ue_material_node_types 查）" % cls_name)
            node = self._create(cls, op.get("x", 0), op.get("y", 0))
            if node is None:
                raise ValueError("创建 %s 失败" % cls_name)
            self._set_props(node, op.get("props"))
            return self._register(op, node)
        if kind == "call":
            fn = unreal.load_asset(str(op.get("function") or ""))
            if not isinstance(fn, unreal.MaterialFunctionInterface):
                raise ValueError("找不到材质函数 %s" % op.get("function"))
            node = self._create(unreal.MaterialExpressionMaterialFunctionCall, op.get("x", 0), op.get("y", 0))
            if not self.lib.set_node_property(node, "MaterialFunction", fn.get_path_name()):
                raise ValueError("调用 %s 失败：%s" % (fn.get_path_name(), _last_error()))
            return self._register(op, node)
        if kind == "set":
            node = self.node(op.get("node"))
            self._set_props(node, op.get("props"))
            return node.get_name()
        if kind == "connect":
            src = self.node(op.get("from"))
            pin = str(op.get("from_output") or "")
            if op.get("to_property"):
                if not self.is_material:
                    raise ValueError("材质函数没有材质输出：连到 FunctionOutput 节点")
                if not MEL.connect_material_property(src, pin, _material_property(op["to_property"])):
                    raise ValueError("连到材质输出 %s 失败（输出口 %r 对吗？）" % (op["to_property"], pin))
                return "%s → %s" % (src.get_name(), op["to_property"])
            dst = self.node(op.get("to"))
            to_input = str(op.get("to_input") or "")
            to_input = "" if to_input in (DEFAULT_PIN, "None") else to_input
            if not MEL.connect_material_expressions(src, pin, dst, to_input):
                names = list(MEL.get_material_expression_input_names(dst))
                raise ValueError("连接 %s.%s → %s.%s 失败（%s 的输入口：%s）"
                                 % (src.get_name(), pin, dst.get_name(), to_input, dst.get_name(), names))
            return "%s → %s.%s" % (src.get_name(), dst.get_name(), to_input)
        if kind == "disconnect":
            if op.get("property"):
                if not self.lib.disconnect_property(self.owner, _material_property(op["property"])):
                    raise ValueError(_last_error())
                return str(op["property"])
            node = self.node(op.get("node"))
            if not self.lib.disconnect_input(node, str(op.get("input") or "")):
                raise ValueError(_last_error())
            return node.get_name()
        if kind == "delete":
            node = self.node(op.get("node"))
            name = node.get_name()
            if self.is_material:
                MEL.delete_material_expression(self.owner, node)
            else:
                MEL.delete_material_expression_in_function(self.owner, node)
            return name
        if kind == "move":
            node = self.node(op.get("node"))
            self.lib.set_node_position(node, int(op.get("x", 0)), int(op.get("y", 0)))
            return node.get_name()
        if kind == "copy":
            src = self.node(op.get("node"))
            node = MEL.duplicate_material_expression(self.owner if self.is_material else None,
                                                     None if self.is_material else self.owner, src)
            if node is None:
                raise ValueError("复制 %s 失败" % src.get_name())
            self.lib.set_node_position(node, int(op.get("x", src.material_expression_editor_x + 50)),
                                       int(op.get("y", src.material_expression_editor_y + 150)))
            return self._register(op, node)
        if kind == "comment":
            if op.get("nodes"):
                ns = [self.node(n) for n in op["nodes"]]
                xs = [n.material_expression_editor_x for n in ns]
                ys = [n.material_expression_editor_y for n in ns]
                x, y, w, h = min(xs) - 60, min(ys) - 80, max(xs) - min(xs) + 360, max(ys) - min(ys) + 260
            else:
                x, y, w, h = (int(op.get(k, d)) for k, d in (("x", 0), ("y", 0), ("w", 400), ("h", 300)))
            node = self.lib.add_comment(self.owner, str(op.get("text") or ""), x, y, w, h)
            if node is None:
                raise ValueError(_last_error())
            return self._register(op, node)
        if kind == "edit_code":
            node = self.node(op.get("node"))
            if not isinstance(node, unreal.MaterialExpressionCustom):
                raise ValueError("%s 不是 Custom（HLSL）节点" % node.get_name())
            code = node.get_editor_property("code")
            old, new = str(op.get("old") or ""), str(op.get("new") or "")
            count = code.count(old) if old else 0
            if count == 0:
                raise ValueError("%s 的代码里没有这段原文（要逐字一致，含缩进）" % node.get_name())
            if count > 1 and not op.get("replace_all"):
                raise ValueError("这段原文在代码里出现 %d 次：带更多上下文，或 replace_all=true" % count)
            if not self.lib.set_node_property(node, "Code", '"%s"' % code.replace(old, new).replace("\\", "\\\\")
                                              .replace('"', '\\"').replace("\n", "\\n").replace("\r", "").replace("\t", "\\t")):
                raise ValueError(_last_error())
            return node.get_name()
        if kind == "collapse":
            names = [self.node(n).get_name() for n in op.get("nodes") or []]
            path = str(op.get("function") or "").strip()
            if path.count(".") == 1:
                path = path.split(".")[0]
            call = self.lib.collapse_to_function(self.owner, names, path)
            if call is None:
                raise ValueError("收成材质函数失败：%s" % _last_error())
            self.new_functions.append(call.get_editor_property("material_function"))
            return self._register(op, call)
        if kind == "layout":
            if self.is_material:
                MEL.layout_material_expressions(self.owner)
            else:
                MEL.layout_material_function_expressions(self.owner)
            return "layout"
        raise ValueError("不认识的操作 %r（add / call / set / connect / disconnect / delete / move / copy / comment / "
                         "edit_code / collapse / layout）" % kind)


def material_edit(args, stop):
    """一次提交一批节点图操作；任何一步失败就整体撤回。改完自动重编、读编译错误、自检；save=true 且没有编译错误时保存。"""
    if _lib() is None:
        return _err(_NO_HELPER)
    r = _resolve(args)
    if isinstance(r, str):
        return _err(r)
    owner, trail = r
    path = owner.get_path_name()
    if _is_engine(path):
        return _err("%s 是引擎自带资产，不改（会影响所有工程）。要改就先复制到工程里（EditorAssetLibrary.duplicate_asset）" % path)
    ops = list(args.get("ops") or [])
    if not ops:
        return _err("需要 ops（操作列表）")
    lib = _lib()
    before = lib.snapshot(owner)          # 整批撤回点；成功后也作为这一轮的检查点
    if before is None:
        return _err("拍快照失败：%s" % _last_error())
    ed = _Editor(owner)
    done = []

    def rollback():
        _refresh(lib.restore(owner, before) or owner)
        for fn in ed.new_functions:      # collapse 已经新建的函数资产：没保存过，删掉
            try:
                unreal.EditorAssetLibrary.delete_loaded_asset(fn)
            except Exception:
                pass

    for i, op in enumerate(ops):
        if stop.is_set():
            rollback()
            return _err("用户停止：本次的 %d 个操作已全部撤回" % len(ops))
        try:
            done.append(ed.apply(op))
        except Exception as e:
            rollback()
            return _err("第 %d 个操作（%s）失败：%s。本次全部撤回，节点图没有变化" % (i + 1, op.get("op"), e))
    owner = unreal.load_asset(path)
    cid = _checkpoint(owner, str(args.get("_turn") or ""), "ue_material_edit 之前", before)
    _refresh(owner)
    for fn in ed.new_functions:
        MEL.update_material_function(fn, None)
    errors = _compile_report(owner)
    graph = _graph(owner)
    out = {"where": trail, "applied": done, "created": {k: v.get_name() for k, v in ed.ids.items()}}
    out.update(_check(graph))
    out["compile_errors"] = {k: v for k, v in errors.items() if v}
    stats = _stats(owner)
    if stats:
        out["stats"] = stats
    if cid:
        out["checkpoint"] = cid
    users = [p for p in _referencers(owner) if p != owner.get_outermost().get_name()]
    if not isinstance(owner, unreal.Material) and users:
        out["used_by"] = users[:20]
    has_errors = any(errors.values())
    if args.get("save"):
        if has_errors:
            out["saved"] = False
            out["note"] = "有编译错误，没有保存"
        else:
            for a in [owner] + ed.new_functions:
                unreal.EditorAssetLibrary.save_loaded_asset(a, False)
            out["saved"] = True
    else:
        out["saved"] = False
    return _ok(out)


def material_restore(args, stop):
    """列出 / 回滚检查点。回滚前先把当前状态再存一个检查点，可以再滚回来。"""
    if _lib() is None:
        return _err(_NO_HELPER)
    r = _resolve(dict(args, path=""))
    if isinstance(r, str):
        return _err(r)
    owner, _trail = r
    items = _CHECKPOINTS.get(owner.get_path_name()) or []
    cid = str(args.get("checkpoint") or "").strip()
    if not cid:
        return _ok({"asset": owner.get_path_name(), "checkpoints": [
            {"id": c["id"], "label": c["label"], "age_s": int(time.time() - c["time"])} for c in reversed(items)],
            "note": "检查点在 UE 内存里，UE 重启后清空"})
    target = next((c for c in items if c["id"] == cid), None)
    if target is None:
        return _err("没有检查点 %s（不传 checkpoint 列出全部）" % cid)
    keep = _checkpoint(owner, "", "回滚到 %s 之前" % cid)
    restored = _lib().restore(owner, target["snapshot"])
    if restored is None:
        return _err("回滚失败：%s" % _last_error())
    _refresh(restored)
    out = {"asset": restored.get_path_name(), "restored": cid, "saved": False,
           "note": "已回滚但没有保存；确认后用 ue_save 或 ue_material_edit(save=true) 保存"}
    if keep:
        out["undo_checkpoint"] = keep
    return _ok(out)


# ─────────────────────────── 查节点类型 / 材质函数 ───────────────────────────

_TYPE_PROBE = []
# 常用叫法 → 类名里的词（节点类型按类名 + 文档搜）
_NODE_ALIASES = {"lerp": "linearinterpolate", "mul": "multiply", "div": "divide", "sub": "subtract",
                 "clamp01": "saturate", "uv": "texturecoordinate", "texcoord": "texturecoordinate",
                 "pow": "power", "dot": "dotproduct", "cross": "crossproduct",
                 "mask": "componentmask", "append": "appendvector"}


def _probe_material():
    if not _TYPE_PROBE:
        _TYPE_PROBE.append(unreal.new_object(unreal.Material, name="HAgentNodeTypeProbe"))
    return _TYPE_PROBE[0]


def _doc_line(cls):
    doc = (getattr(cls, "__doc__", "") or "").strip().splitlines()
    return doc[0][:200] if doc else ""


def material_node_types(args, stop):
    """按关键词找材质节点类型（输入口、输出口、属性）和现成的材质函数（含引擎函数库，复用优先）。"""
    words = [_NODE_ALIASES.get(w, w) for w in str(args.get("query") or "").lower().split() if w]
    if not words:
        return _err("需要 query（关键词，如 'lerp'、'normal blend'、'world aligned'）")
    kind = str(args.get("kind") or "all").lower()
    out = {}
    if kind in ("all", "node"):
        hits = []
        for name in dir(unreal):
            if not name.startswith(NODE_PREFIX) or name == NODE_PREFIX:
                continue
            cls = getattr(unreal, name)
            if not isinstance(cls, type) or not issubclass(cls, unreal.MaterialExpression):
                continue
            text = (name + " " + _doc_line(cls)).lower()
            if all(w in text for w in words):
                hits.append(cls)
        nodes = []
        lib = _lib()
        probe = _probe_material()
        for cls in hits[:15]:
            item = {"class": _short(cls.__name__), "doc": _doc_line(cls)}
            try:
                e = MEL.create_material_expression(probe, cls, 0, 0)
                item["inputs"] = [_pin(str(n)) for n in MEL.get_material_expression_input_names(e)]
                if lib is not None:
                    d = json.loads(lib.describe_node(probe, e.get_name()) or "{}")
                    if d.get("outputs"):
                        item["outputs"] = d["outputs"]
                    item["props"] = sorted((d.get("props") or {}).keys())[:30]
                MEL.delete_material_expression(probe, e)
            except Exception:
                pass
            nodes.append(item)
        out["nodes"] = nodes
        out["node_matches"] = len(hits)
    if kind in ("all", "function"):
        reg = unreal.AssetRegistryHelpers.get_asset_registry()
        found = []
        for data in reg.get_assets_by_class(unreal.TopLevelAssetPath("/Script/Engine", "MaterialFunction"), False) or []:
            pkg = str(data.package_name)
            if all(w in pkg.lower() for w in words):
                found.append(pkg)
        found.sort(key=lambda p: (_is_engine(p), len(p)))
        funcs = []
        for pkg in found[:10]:
            fn = unreal.load_asset(pkg)
            item = {"function": pkg, "engine": _is_engine(pkg)}
            if isinstance(fn, unreal.MaterialFunction):
                try:
                    item["description"] = str(fn.get_editor_property("description") or "")[:200]
                except Exception:
                    pass
                if _lib() is not None:
                    g = _graph(fn)
                    item["inputs"] = [(n.get("props") or {}).get("InputName", "") for n in g["nodes"]
                                      if n["class"] == "MaterialExpressionFunctionInput"]
                    item["outputs"] = [(n.get("props") or {}).get("OutputName", "") for n in g["nodes"]
                                       if n["class"] == "MaterialExpressionFunctionOutput"]
            funcs.append(item)
        out["functions"] = funcs
        out["function_matches"] = len(found)
    return _ok(out)


TOOLS = {"material_graph": material_graph, "material_edit": material_edit,
         "material_restore": material_restore, "material_node_types": material_node_types}
