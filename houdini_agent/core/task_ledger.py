# -*- coding: utf-8 -*-
"""任务台账（task ledger）：长任务的状态锚点，压缩/重启后不丢上下文。

背景：森林场景那种几百次工具调用的长任务，对话压缩后"已建了哪些节点、
遵循什么命名约定、当前推进到哪一步"会丢——Agent 只能重新探测整个网络，
甚至重复创建。Meshy 的任务台账（cache/meshy/index.json）已验证该模式。

设计：
  - 记录源 = _node_changes（bridge/主线程两条路径都已经产出），零新增 hook
  - 每个 .hip 文件一个账本：cache/ledger/<hip 主名>.json
  - 内容：创建/删除的节点路径（带类型、时间、来源工具）、最近操作摘要
  - 注入点：压缩时附在摘要尾部（token_optimizer 侧）；新会话开始时读
    （controller 侧）——两处都只取顶部摘要（≤200 token）
"""

import json
import time
from pathlib import Path
from typing import Optional

_MAX_ENTRIES = 400      # 每账本最大条目（老的淘汰）
_SUMMARY_MAX_ITEMS = 12  # 注入摘要最多列多少条节点


def _ledger_dir() -> Path:
    """cache/ledger/（shared.get_cache_dir；shared 不可用时退回 repo 根 cache/）。"""
    try:
        from shared.common_utils import get_cache_dir
        root = Path(get_cache_dir())
    except Exception:
        root = Path(__file__).resolve().parents[2] / "cache"
    d = root / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ledger_path(hip_path: str) -> Path:
    """hip 文件路径 → 账本文件路径（同名不同目录不冲突：哈希后缀）。"""
    base = Path(hip_path or "unsaved.hip").stem or "unsaved"
    key = json.dumps([str(hip_path or "")], ensure_ascii=False)
    digest = __import__("hashlib").md5(key.encode("utf-8")).hexdigest()[:8]
    return _ledger_dir() / ("%s_%s.json" % (base, digest))


def load(hip_path: str) -> dict:
    """读账本；无/损坏返回空结构。"""
    p = _ledger_path(hip_path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("created", [])
            data.setdefault("deleted", [])
            data.setdefault("turns", 0)
            data.setdefault("updated_at", 0)
            return data
    except Exception:
        pass
    return {"created": [], "deleted": [], "turns": 0, "updated_at": 0}


def save(hip_path: str, data: dict) -> None:
    try:
        p = _ledger_path(hip_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        data["updated_at"] = time.time()
        data["created"] = data.get("created", [])[-_MAX_ENTRIES:]
        data["deleted"] = data.get("deleted", [])[-_MAX_ENTRIES:]
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    except Exception:
        pass  # 台账是辅助设施，任何失败都不影响主流程


def record(hip_path: str, node_changes: Optional[dict], tool_name: str = "") -> None:
    """把一次 _node_changes 记入账本（created/deleted 各带来源工具+时间）。"""
    if not node_changes or not isinstance(node_changes, dict):
        return
    if not (node_changes.get("created") or node_changes.get("deleted")):
        return
    data = load(hip_path)
    ts = time.time()
    for n in node_changes.get("created") or []:
        if isinstance(n, dict) and n.get("path"):
            data["created"].append({
                "path": n["path"], "type": n.get("type", ""),
                "tool": tool_name, "ts": ts})
    for n in node_changes.get("deleted") or []:
        if isinstance(n, dict) and n.get("path"):
            data["deleted"].append({
                "path": n["path"], "type": n.get("type", ""),
                "tool": tool_name, "ts": ts})
    data["turns"] = int(data.get("turns", 0)) + 1
    # 已删除的节点从 created 里移除（账本反映当前场景状态，不是历史日志）
    dead = {n.get("path") for n in data["deleted"]}
    if dead:
        data["created"] = [c for c in data["created"] if c.get("path") not in dead]
    save(hip_path, data)


def record_from_result(hip_path: str, tool_name: str, result: dict) -> None:
    """便捷入口：从工具结果 dict 提取 _node_changes 并记录。"""
    if not isinstance(result, dict):
        return
    record(hip_path, result.get("_node_changes"), tool_name)


def summary(hip_path: str, max_items: int = _SUMMARY_MAX_ITEMS) -> str:
    """当前场景台账的紧凑摘要（注入压缩摘要尾部/新会话开头）。
    返回空串表示无可注入内容。"""
    data = load(hip_path)
    created = data.get("created") or []
    if not created:
        return ""
    lines = ["[场景台账] 本 hip 文件中 Agent 此前创建、当前仍存在的节点（最新在后）："]
    for c in created[-max_items:]:
        lines.append("- %s (%s%s)" % (
            c.get("path", "?"), c.get("type", "?"),
            (", via %s" % c.get("tool")) if c.get("tool") else ""))
    if len(created) > max_items:
        lines.append("- …共 %d 个（仅列最近 %d）" % (len(created), max_items))
    return "\n".join(lines)


def reset(hip_path: str) -> None:
    """清账本（新场景/用户显式 Clear 时）。"""
    try:
        _ledger_path(hip_path).unlink(missing_ok=True)
    except Exception:
        pass
