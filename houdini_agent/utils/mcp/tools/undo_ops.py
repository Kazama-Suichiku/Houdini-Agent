# -*- coding: utf-8 -*-
"""撤销卡片用的快照与还原：参数改动（set_node_parameter）和删除节点（delete_node）。

不用 hou.undos.performUndo()——那会把用户在 agent 操作之后的手动编辑一起回滚。
快照在改动前于 Houdini 主线程里取，能过 JSON；还不原样的地方一律写进返回的问题列表。
"""
from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from houdini_agent.utils.app_dirs import data_path

_KEEP_SECONDS = 3 * 86400       # 撤销卡片只在本次运行里有效，节点文件留三天足够


# ───────────────────────── 参数 ─────────────────────────

def _is_string(hou, parm) -> bool:
    return parm.parmTemplate().type() == hou.parmTemplateType.String


def parm_state(hou, parm) -> Dict[str, Any]:
    """一个分量参数的原样内容：全部关键帧（表达式也是关键帧），或未展开的字符串 / 数值。
    parm.set() 会顺着通道引用写到被引用的参数上，所以记的是真正被写的那个。"""
    parm = parm.getReferencedParm()
    state: Dict[str, Any] = {"path": parm.path()}
    keys = parm.keyframes()
    if keys:
        state["keys"] = [k.asJSON() for k in keys]
    elif _is_string(hou, parm):
        state["value"] = parm.unexpandedString()
    else:
        state["value"] = parm.eval()
    return state


def shown_value(hou, parm) -> Any:
    """给人看的当前值：表达式原文、关键帧数量，字符串不展开变量。"""
    keys = parm.keyframes()
    if len(keys) == 1:
        return parm.expression() if keys[0].isExpressionSet() else parm.eval()
    if keys:
        return "%d 个关键帧" % len(keys)
    return parm.unexpandedString() if _is_string(hou, parm) else parm.eval()


def restore_parms(hou, states: List[Dict[str, Any]]) -> List[str]:
    """把各分量写回快照内容；返回没还原成的说明。"""
    problems = []
    for st in states:
        parm = hou.parm(st["path"])
        if parm is None:
            problems.append("参数 %s 已不存在" % st["path"])
            continue
        try:
            parm.revertToDefaults()          # 先清掉表达式和通道引用，否则 set() 会顺着引用写到别的参数
            if "keys" in st:
                for data in st["keys"]:
                    key = hou.StringKeyframe() if _is_string(hou, parm) else hou.Keyframe()
                    key.fromJSON(data)
                    parm.setKeyframe(key)
            else:
                parm.set(st["value"])
        except Exception as exc:
            problems.append("参数 %s：%s" % (st["path"], exc))
    return problems


# ───────────────────────── 节点 ─────────────────────────

def _links(hou, item) -> List[List[Any]]:
    """节点或连线点的全部输入：[[输入口, 来源路径, 来源输出口], …]，来源可以是节点、连线点或子网入口。"""
    if isinstance(item, hou.NetworkDot):
        src = item.inputItem()
        return [[0, src.path(), item.inputItemOutputIndex()]] if src is not None else []
    return [[c.inputIndex(), c.inputItem().path(), c.inputItemOutputIndex()]
            for c in item.inputConnections() if c.inputItem() is not None]


def _set_links(hou, item, links: List[List[Any]]) -> List[str]:
    """把输入改成 links；已经一致就不动。返回没接上的说明。"""
    if _links(hou, item) == links:
        return []
    problems = []
    want = {idx: (src, out) for idx, src, out in links}
    for idx in sorted({i for i, _s, _o in _links(hou, item)} - set(want), reverse=True):
        item.setInput(idx, None)
    for idx, (src, out) in sorted(want.items()):
        source = hou.item(src)
        if source is None:
            problems.append("%s 的输入 %d 原来接 %s，它已不存在" % (item.path(), idx, src))
            continue
        try:
            item.setInput(idx, source, out)
        except Exception as exc:
            problems.append("%s 的输入 %d 接不回 %s：%s" % (item.path(), idx, src, exc))
    return problems


def snapshot_node(hou, node) -> Optional[Dict[str, Any]]:
    """删除前快照：节点连同内部内容用 Houdini 自己的网络文件存（参数、关键帧、附加参数、锁定几何都在），
    另记它和下游的连线。存不下来返回 None。"""
    folder = data_path("undo_nodes")
    target = folder / ("%s.cpio" % uuid.uuid4().hex)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.cpio"):
            if time.time() - old.stat().st_mtime > _KEEP_SECONDS:
                old.unlink()
        parent = node.parent()
        parent.saveItemsToFile((node,), target.as_posix())
        box = node.parentNetworkBox()
        return {
            "node_type": node.type().name(), "node_path": node.path(), "parent_path": parent.path(),
            "file": target.as_posix(), "inputs": _links(hou, node),
            "box": box.name() if box is not None else "",
            "downstream": [{"path": p, "before": _links(hou, hou.item(p))} for p in
                           dict.fromkeys(c.outputItem().path() for c in node.outputConnections())],
        }
    except Exception as exc:
        print("[MCP Client] 删除快照失败 %s: %s" % (node.path(), exc))
        return None


def note_deleted(hou, snapshot: Dict[str, Any]) -> None:
    """删除之后记下游的连线：Houdini 会把它们改接到被删节点的上游，还原时据此分辨用户有没有再改过。"""
    for d in snapshot["downstream"]:
        item = hou.item(d["path"])
        d["after"] = _links(hou, item) if item is not None else None


def restore_node(hou, snap: Dict[str, Any]) -> Tuple[str, List[str]]:
    """从 snapshot_node 的快照还原。返回 (节点路径, 没还原成的说明)；节点本身还原不了就抛异常。"""
    path = snap["node_path"]
    if hou.node(path) is not None:
        raise ValueError("%s 已经存在，没有再还原一份" % path)
    parent = hou.node(snap["parent_path"])
    if parent is None:
        raise ValueError("原来的网络 %s 已不存在" % snap["parent_path"])
    known = {c.sessionId() for c in parent.children()}
    parent.loadItemsFromFile(snap["file"])
    node = next((c for c in parent.children() if c.sessionId() not in known), None)
    if node is None:
        raise ValueError("快照文件里没有载入出节点：%s" % snap["file"])
    problems = [] if node.path() == path else ["名字变成了 %s" % node.path()]
    problems += _set_links(hou, node, snap["inputs"])
    for d in snap["downstream"]:
        item = hou.item(d["path"])
        if item is None:
            problems.append("下游 %s 已不存在" % d["path"])
        elif _links(hou, item) not in (d["after"], d["before"]):
            problems.append("下游 %s 的连线在删除之后又改过，没有动它" % d["path"])
        else:
            problems += _set_links(hou, item, d["before"])
    if snap["box"]:
        box = next((b for b in parent.networkBoxes() if b.name() == snap["box"]), None)
        if box is not None:
            box.addItem(node)
    return node.path(), problems
