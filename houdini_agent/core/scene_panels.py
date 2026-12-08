# -*- coding: utf-8 -*-
"""场景面板：跟着 .hip 走的参数控制面板（用户操控场景的主要入口，面向不懂 Houdini 的用户）。

一个 .hip 可以有多个面板；面板定义是 JSON，存在 /obj 的 user data（键 PANELS_KEY）里，随场景保存、
另存、复制。每个控件只绑定「节点路径 + 参数名」；节点或参数没了，那一个控件失效，其余照常可用。

本模块只有纯逻辑与发到 Houdini 执行的代码模板（无 Qt / bridge 依赖，便于单元测试）：
  normalize_panel   校验 / 补全模型或界面给的面板定义
  covering_panels   一个节点路径落在哪些面板的覆盖范围里
  rewrite_paths     节点改名 / 移动后改写绑定
  summary_text      每轮附给模型的面板概况
  nudge_message     回合结束时「改了面板覆盖的节点却没更新面板」等提醒
Houdini 端模板（配合 checkpoints.args_prelude 用 app_exec 执行，结果放在 _result）：
  LOAD_CODE / SAVE_CODE / INSPECT_CODE / SET_CODE
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

PANELS_KEY = "houdini_agent_panels"
SPEC_VERSION = 1
CONTROL_TYPES = ("auto", "float", "int", "toggle", "menu", "string", "color", "vector", "button")
# 新建节点达到这个数、且不在任何面板覆盖范围内时，回合结束提醒一次「考虑做面板」
UNPANELED_NODES_NUDGE = 5


# ─────────────────────────── 定义校验 ───────────────────────────

def _slug(text: str, fallback: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", str(text or "")).strip("_").lower()
    return s or fallback


def _num(v: Any) -> Optional[float]:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _parent(path: str) -> str:
    path = str(path or "").rstrip("/")
    return path.rsplit("/", 1)[0] or "/" if "/" in path else path


def _common_prefix(paths: Sequence[str]) -> str:
    parts = [p.strip("/").split("/") for p in paths if p]
    if not parts:
        return ""
    out = []
    for seg in zip(*parts):
        if all(s == seg[0] for s in seg):
            out.append(seg[0])
        else:
            break
    return "/" + "/".join(out) if out else "/"


def normalize_panel(panel: Any, app: str = "houdini") -> Tuple[Optional[dict], List[str]]:
    """校验并补全一个面板定义。返回 (面板, 问题列表)；有问题时面板为 None。
    app="unreal"：node 是 actor（label / 路径）或资产路径，parm 是属性 / 参数（见 plugins/unreal/ue_panels）。

    面板: {"id"?, "title", "description"?, "scope"?: [网络路径], "groups": [{"title", "controls": [控件]}],
           "presets"?: [{"name", "values": {控件 id: 值}}]}
    控件: {"id"?, "label", "help"?, "node", "parm", "type"?: auto|float|int|toggle|menu|string|color|vector|button,
           "min"?, "max"?, "step"?}
    """
    problems: List[str] = []
    if not isinstance(panel, dict):
        return None, ["面板定义必须是对象"]
    title = str(panel.get("title") or "").strip()
    if not title:
        problems.append("缺少 title（给用户看的面板名，如「森林地形」）")
    pid = _slug(panel.get("id") or title, "panel")
    groups_in = panel.get("groups")
    if not isinstance(groups_in, list) or not groups_in:
        problems.append("groups 至少要有一组控件")
        groups_in = []
    used_ids = set()
    groups: List[dict] = []
    nodes: List[str] = []
    for gi, g in enumerate(groups_in):
        if not isinstance(g, dict):
            problems.append("第 %d 组不是对象" % (gi + 1))
            continue
        controls = []
        for ci, c in enumerate(g.get("controls") or []):
            where = "第 %d 组第 %d 个控件" % (gi + 1, ci + 1)
            if not isinstance(c, dict):
                problems.append(where + "不是对象")
                continue
            node = str(c.get("node") or "").strip()
            parm = str(c.get("parm") or "").strip()
            label = str(c.get("label") or "").strip()
            ctype = str(c.get("type") or "auto").strip().lower()
            if app == "unreal":
                if not node:
                    problems.append("%s：缺少 node（actor 的 label / 路径，或资产路径如 /Game/M/MI_Rock）" % where)
                if not parm:
                    problems.append("%s：缺少 parm（如 location、LightComponent0.intensity、user.SpawnRate、材质参数名）" % where)
            else:
                if not node.startswith("/"):
                    problems.append("%s：node 要写完整路径（如 /obj/terrain/noise1）" % where)
                if not parm:
                    problems.append("%s：缺少 parm（参数名，如 amp；向量 / 颜色写参数组名，如 t、color）" % where)
            if not label:
                problems.append("%s：缺少 label（给用户看的名字，用大白话）" % where)
            if ctype not in CONTROL_TYPES:
                problems.append("%s：type 只能是 %s" % (where, " / ".join(CONTROL_TYPES)))
            cid = _slug(c.get("id") or "%s_%s" % (node.rsplit("/", 1)[-1], parm), "c%d_%d" % (gi, ci))
            base, k = cid, 2
            while cid in used_ids:
                cid, k = "%s_%d" % (base, k), k + 1
            used_ids.add(cid)
            ctl = {"id": cid, "label": label, "node": node, "parm": parm, "type": ctype}
            if str(c.get("help") or "").strip():
                ctl["help"] = str(c["help"]).strip()
            for key in ("min", "max", "step"):
                v = _num(c.get(key))
                if v is not None:
                    ctl[key] = v
            if "min" in ctl and "max" in ctl and ctl["min"] >= ctl["max"]:
                problems.append("%s：min 要小于 max" % where)
            controls.append(ctl)
            if node:
                nodes.append(node)
        if not controls:
            problems.append("第 %d 组没有控件" % (gi + 1))
        groups.append({"title": str(g.get("title") or "").strip() or "参数", "controls": controls})
    scope = [str(s).rstrip("/") for s in (panel.get("scope") or []) if str(s).startswith("/")]
    if app == "unreal":
        scope = []          # UE 面板没有网络范围：绑定的 actor / 资产就是它管的东西
    elif not scope and nodes:
        scope = [_common_prefix([_parent(n) for n in nodes])]
    presets = []
    for p in panel.get("presets") or []:
        if isinstance(p, dict) and str(p.get("name") or "").strip() and isinstance(p.get("values"), dict):
            values = {k: v for k, v in p["values"].items() if k in used_ids}
            if values:
                presets.append({"name": str(p["name"]).strip(), "values": values})
    if problems:
        return None, problems
    out = {"id": pid, "title": title, "scope": scope, "groups": groups, "presets": presets}
    if str(panel.get("description") or "").strip():
        out["description"] = str(panel["description"]).strip()
    return out, []


def controls_of(panel: dict) -> List[dict]:
    return [c for g in panel.get("groups") or [] for c in g.get("controls") or []]


def find_panel(spec: dict, panel_id: str) -> Optional[dict]:
    key = str(panel_id or "").strip()
    for p in (spec or {}).get("panels") or []:
        if p.get("id") == key or p.get("title") == key:
            return p
    return None


def empty_spec() -> dict:
    return {"version": SPEC_VERSION, "panels": []}


def parse_spec(raw: Any) -> dict:
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if not isinstance(raw, dict) or not isinstance(raw.get("panels"), list):
        return empty_spec()
    return {"version": SPEC_VERSION, "panels": [p for p in raw["panels"] if isinstance(p, dict) and p.get("id")]}


# ─────────────────────────── 覆盖范围 / 改名 ───────────────────────────

def _under(path: str, root: str) -> bool:
    path, root = str(path or "").rstrip("/"), str(root or "").rstrip("/")
    return bool(path and root) and (path == root or path.startswith(root + "/"))


def covering_panels(spec: dict, path: str) -> List[dict]:
    """覆盖这个节点的面板：节点在面板 scope 之下，或就是某个控件绑定的节点（或其子节点）。"""
    out = []
    for p in (spec or {}).get("panels") or []:
        roots = list(p.get("scope") or []) + [c.get("node", "") for c in controls_of(p)]
        if any(_under(path, r) for r in roots):
            out.append(p)
    return out


def rewrite_paths(spec: dict, old: str, new: str) -> int:
    """节点从 old 改名 / 移动到 new：改写所有面板里以 old 开头的绑定与 scope。返回改了几处。"""
    old, new = str(old or "").rstrip("/"), str(new or "").rstrip("/")
    if not old or not new or old == new:
        return 0
    n = 0

    def swap(p):
        nonlocal n
        if _under(p, old):
            n += 1
            return new + p[len(old):]
        return p

    for panel in (spec or {}).get("panels") or []:
        panel["scope"] = [swap(s) for s in panel.get("scope") or []]
        for c in controls_of(panel):
            c["node"] = swap(c.get("node", ""))
    return n


# ─────────────────────────── 给模型的文本 ───────────────────────────

def panel_link(panel: dict, app: str = "houdini") -> str:
    """回复里的面板直达链接（Markdown）：用户点一下就打开侧边栏并选中这个面板。UE 面板是 hagent://panel/unreal/<id>。"""
    from urllib.parse import quote
    pid = quote(str(panel.get("id") or ""), safe="")
    return "[打开《%s》面板](hagent://panel/%s%s)" % (panel.get("title") or panel.get("id"), "unreal/" if app == "unreal" else "", pid)


def summary_text(spec: dict, status: Optional[Dict[str, dict]] = None) -> str:
    """每轮附在用户消息后的面板概况（无面板时返回空串）。status: {控件 id: {"ok": bool, "reason"}}。"""
    panels = (spec or {}).get("panels") or []
    if not panels:
        return ""
    lines = ["这个场景（.hip）里的场景面板——用户主要通过它们操控场景（定义存在 .hip 里）："]
    for p in panels:
        ctls = controls_of(p)
        broken = [c for c in ctls if status and not (status.get(c["id"]) or {}).get("ok", True)]
        line = "- 《%s》(id=%s) 覆盖 %s，%d 个控件，链接 %s" % (p.get("title"), p.get("id"), ", ".join(p.get("scope") or []) or "?",
                                                       len(ctls), panel_link(p))
        if broken:
            line += "，%d 个失效：%s" % (len(broken), "; ".join(
                "%s（%s.%s：%s）" % (c["label"], c["node"], c["parm"], (status.get(c["id"]) or {}).get("reason", "失效"))
                for c in broken[:6]))
        lines.append(line)
    lines.append("改到这些范围里的节点时，同一轮里用 get_scene_panel / save_scene_panel 保持面板同步（增删控件、修复失效绑定），"
                 "并在回复里告诉用户面板有什么变化。让用户去调某个效果时，附上对应面板的链接（原样照抄上面的 Markdown），"
                 "用户点一下就能打开面板。")
    return "\n".join(lines)


def nudge_message(spec: dict, touched_ids: Iterable[str], updated_ids: Iterable[str],
                  unpaneled_created: Sequence[str], status: Optional[Dict[str, dict]] = None) -> Optional[str]:
    """回合结束前的提醒：改了面板覆盖的节点却没更新面板 / 面板有失效绑定 / 新搭了一套网络却没有面板。"""
    updated = set(updated_ids or ())
    stale = [find_panel(spec, i) for i in sorted(set(touched_ids or ()) - updated)]
    stale = [p for p in stale if p]
    broken = []
    for p in (spec or {}).get("panels") or []:
        if p.get("id") in updated:
            continue
        bad = [c for c in controls_of(p) if status and not (status.get(c["id"]) or {}).get("ok", True)]
        if bad:
            broken.append((p, bad))
    parts = []
    if stale:
        parts.append("这一轮你改了场景面板覆盖范围里的节点，但没有更新这些面板：%s。" % "、".join(
            "《%s》(%s)" % (p["title"], ", ".join(p.get("scope") or [])) for p in stale))
    if broken:
        parts.append("这些面板有失效的控件（节点或参数已不存在）：%s。" % "；".join(
            "《%s》: %s" % (p["title"], ", ".join("%s(%s.%s)" % (c["label"], c["node"], c["parm"]) for c in bad[:5]))
            for p, bad in broken))
    if parts:
        return ("[场景面板] " + " ".join(parts) + " 用 get_scene_panel 看当前绑定，再用 save_scene_panel 增删控件、"
                "修复绑定，让面板反映场景现在的样子；改完在回复里告诉用户面板有什么变化。确实不需要改就简短说明原因。")
    if len(unpaneled_created) >= UNPANELED_NODES_NUDGE:
        roots = sorted({_parent(p) for p in unpaneled_created})[:4]
        return ("[场景面板] 这一轮新搭了 %d 个节点（%s），还没有场景面板覆盖它们。用户主要通过场景面板操控场景："
                "如果这套设置有用户之后会想调的效果，用 save_scene_panel 做一个面板（先 run_skill('scene-panel')），"
                "并告诉用户怎么用；只是临时 / 测试节点就不用。" % (len(unpaneled_created), ", ".join(roots)))
    return None


# ─────────────────────────── Houdini 端代码模板 ───────────────────────────
# 都在 Houdini 主线程执行；_A 由 checkpoints.args_prelude 注入，结果放 _result。

LOAD_CODE = r'''
import json as _j
_o = hou.node("/obj")
_raw = _o.userData("%s") if _o is not None else None
_result = {"hip": hou.hipFile.path(), "spec": _j.loads(_raw) if _raw else None}
''' % PANELS_KEY

SAVE_CODE = r'''
import json as _j
_o = hou.node("/obj")
if _A.get("spec") and _A["spec"].get("panels"):
    _o.setUserData("%s", _j.dumps(_A["spec"], ensure_ascii=False))
else:
    _o.destroyUserData("%s", must_exist=False)
_result = {"hip": hou.hipFile.path(), "saved": True}
''' % (PANELS_KEY, PANELS_KEY)

# 输入 _A["controls"] = [{"id","node","parm"}]；输出每个控件的状态、参数定义与当前值
INSPECT_CODE = r'''
def _bind(_n, _name):
    """(parm 列表, 是否单个分量)：写组名（t / color）→ 整组；写分量名（ty / colorr）→ 只这一个分量。"""
    _p = _n.parm(_name)
    if _p is not None and _p.tuple().name() != _name:
        return [_p], True
    _pt = _n.parmTuple(_name)
    return (list(_pt), False) if _pt is not None else (None, False)

def _kind(_t, _size):
    _tt = _t.type()
    if _tt == hou.parmTemplateType.Toggle:
        return "toggle"
    if _tt == hou.parmTemplateType.Button:
        return "button"
    if _tt == hou.parmTemplateType.Ramp:
        return "ramp"
    if _tt == hou.parmTemplateType.Menu or (getattr(_t, "menuItems", None) and _t.menuItems() and _size == 1):
        return "menu"
    if _tt in (hou.parmTemplateType.Float, hou.parmTemplateType.Int):
        if _size > 1:
            return "color" if _t.namingScheme() == hou.parmNamingScheme.RGBA else "vector"
        return "float" if _tt == hou.parmTemplateType.Float else "int"
    if _tt == hou.parmTemplateType.String:
        _st = _t.stringType()
        if _st == hou.stringParmType.FileReference:
            return "file"
        if _st in (hou.stringParmType.NodeReference, hou.stringParmType.NodeReferenceList):
            return "node"
        return "string"
    return "other"

def _driven(_ps):
    """参数被表达式或关键帧驱动时返回 ("expression"|"animation", 说明)；面板上只读，免得覆盖掉。"""
    for _x in _ps:
        _keys = _x.keyframes()
        if len(_keys) > 1:
            return "animation", "%d 个关键帧" % len(_keys)
        if _keys:
            try:
                _e = _x.expression()
            except hou.OperationFailed:
                _e = ""
            if _e and _e.strip() not in ("", repr(_x.eval()), str(_x.eval())):
                return "expression", _e[:120]
    return None, ""

def _ramp(_p, _t):
    _r = _p.evalAsRamp()
    _bases = [str(_b).split(".")[-1] for _b in _r.basis()]
    return {"color": bool(_r.isColor()), "keys": list(_r.keys()), "values": [list(_v) if isinstance(_v, tuple) else _v for _v in _r.values()],
            "basis": _bases}

_out = {}
for _c in _A.get("controls") or []:
    _n = hou.node(_c.get("node") or "")
    if _n is None:
        _out[_c["id"]] = {"ok": False, "reason": "节点不存在"}
        continue
    _ps, _single = _bind(_n, _c.get("parm") or "")
    if not _ps:
        _out[_c["id"]] = {"ok": False, "reason": "参数不存在"}
        continue
    _t = _ps[0].parmTemplate()
    _k = _kind(_t, len(_ps))
    _d = {"ok": True, "kind": _k, "parm_label": _t.label(), "size": len(_ps),
          "disabled": bool(_ps[0].isDisabled()), "node_type": _n.type().name()}
    if _k in ("float", "int", "vector", "color"):
        _d["min"], _d["max"] = _t.minValue(), _t.maxValue()
    _how, _note = _driven(_ps)
    if _how:
        _d["driven"], _d["driven_note"] = _how, _note
    if _k == "ramp":
        _d["ramp"] = _ramp(_ps[0], _t)
    if _k == "menu":
        _d["items"], _d["labels"] = list(_t.menuItems()), list(_t.menuLabels())
        _raw = _ps[0].eval()
        _d["value"] = _d["items"][_raw] if isinstance(_raw, int) and 0 <= _raw < len(_d["items"]) else _ps[0].evalAsString()
    elif _k not in ("button", "ramp", "other"):
        _v = [_x.eval() for _x in _ps]
        _d["value"] = _v[0] if len(_v) == 1 else _v
    _out[_c["id"]] = _d
_result = {"hip": hou.hipFile.path(), "controls": _out}
'''

# 输入 _A["sets"] = [{"node","parm","value"|"press": true}]；一次 undo 组里设完
SET_CODE = r'''
_done, _errs = [], []
for _s in _A.get("sets") or []:
    _n = hou.node(_s.get("node") or "")
    _name = _s.get("parm") or ""
    _ps = None
    if _n is not None:
        _p = _n.parm(_name)
        if _p is not None and _p.tuple().name() != _name:
            _ps = [_p]                                      # 单个分量（ty / colorr）
        elif _n.parmTuple(_name) is not None:
            _ps = list(_n.parmTuple(_name))
    if not _ps:
        _errs.append("%s.%s 不存在" % (_s.get("node"), _name))
        continue
    try:
        _v = _s.get("value")
        _t = _ps[0].parmTemplate()
        _items = tuple(getattr(_t, "menuItems", lambda: ())() or ())
        if not _s.get("press") and any(len(_x.keyframes()) > 0 for _x in _ps):
            _errs.append("%s.%s 由表达式或关键帧驱动，没有改（改驱动它的参数，或先在 Houdini 里删掉表达式 / 关键帧）"
                         % (_s.get("node"), _name))
            continue
        if _s.get("press"):
            _ps[0].pressButton()
        elif isinstance(_v, dict) and "keys" in _v and _t.type() == hou.parmTemplateType.Ramp:
            _cur = _ps[0].evalAsRamp()
            _vals = [tuple(_x) if isinstance(_x, list) else _x for _x in _v["values"]]
            _basis = [getattr(hou.rampBasis, _b, hou.rampBasis.Linear) for _b in _v.get("basis") or []] or \
                     [_cur.basis()[0] if _cur.basis() else hou.rampBasis.Linear] * len(_vals)
            _ps[0].set(hou.Ramp(tuple(_basis), tuple(_v["keys"]), tuple(_vals)))
        elif isinstance(_v, list):
            for _x, _y in zip(_ps, _v):
                _x.set(_y)
        elif isinstance(_v, str) and _v in _items:
            try:
                _ps[0].set(_v)                              # 字符串菜单 / 接受 token 的菜单
            except Exception:
                _ps[0].set(_items.index(_v))                # 整数（序号）菜单
        elif _t.type() == hou.parmTemplateType.Toggle:
            _ps[0].set(1 if _v else 0)
        else:
            _ps[0].set(_v)
        _done.append("%s.%s" % (_s["node"], _name))
    except Exception as _e:
        _errs.append("%s.%s: %s" % (_s.get("node"), _name, _e))
_result = {"done": _done, "errors": _errs}
'''
