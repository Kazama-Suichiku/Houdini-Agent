from __future__ import annotations

import fnmatch
import math
from typing import Any, Optional, Dict, List, Tuple

from . import undo_ops

try:
    import hou  # type: ignore
except Exception:
    hou = None  # type: ignore


class ParamOpsMixin:
    """Parameter get/set operations."""

    def set_parameter(self, node_path: str, param_name: str, value: Any) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """设置节点参数（设置前自动快照旧值，支持撤销）

        Returns:
            (success, message, undo_snapshot)
            undo_snapshot 包含 node_path, param_name, old_value, new_value（显示用）和 parms（还原用）；
            内容没有变化时为 None
        """
        if hou is None:
            return False, "未检测到 Houdini API", None

        node = hou.node(node_path)
        if node is None:
            return False, f"未找到节点: {node_path}", None

        # 尝试获取参数
        parm = node.parm(param_name)
        if parm is None:
            # 尝试作为元组参数
            parm_tuple = node.parmTuple(param_name)
            if parm_tuple is None:
                # 列出相似参数名帮助 AI 纠正
                try:
                    all_parms = [p.name() for p in node.parms()]
                    hint_lower = param_name.lower()
                    similar = [p for p in all_parms if hint_lower in p.lower() or p.lower() in hint_lower][:8]
                    err = f"节点 {node_path} 不存在参数 '{param_name}'"
                    if similar:
                        err += f"\n相似参数: {', '.join(similar)}"
                    else:
                        # 列出前 15 个参数供参考
                        sample = all_parms[:15]
                        err += f"\n该节点可用参数(前15): {', '.join(sample)}"
                        if len(all_parms) > 15:
                            err += f" ... 共 {len(all_parms)} 个"
                except Exception:
                    err = f"未找到参数: {param_name}"
                return False, err, None

            if isinstance(value, (list, tuple)):
                try:
                    old_value = [undo_ops.shown_value(hou, p) for p in parm_tuple]
                    before = [undo_ops.parm_state(hou, p) for p in parm_tuple]
                    parm_tuple.set(value)
                    new_value = list(parm_tuple.eval())
                    snapshot = self._parm_change(node_path, param_name, old_value, new_value, before, parm_tuple)
                    return True, f"已设置 {node_path} {param_name}: {old_value} → {new_value}", snapshot
                except Exception as exc:
                    return False, f"设置失败: {exc}", None
            else:
                return False, f"参数 {param_name} 需要列表或元组值", None

        try:
            old_value = undo_ops.shown_value(hou, parm)
            before = [undo_ops.parm_state(hou, parm)]
            parm.set(value)
            actual_value = parm.eval()
            snapshot = self._parm_change(node_path, param_name, old_value, actual_value, before, [parm])
            return True, f"已设置 {node_path} {param_name}: {old_value} → {actual_value}", snapshot
        except Exception as exc:
            return False, f"设置失败: {exc}", None

    @staticmethod
    def _parm_change(node_path, param_name, old_value, new_value, before, parms) -> Optional[Dict[str, Any]]:
        if [undo_ops.parm_state(hou, p) for p in parms] == before:
            return None
        return {"node_path": node_path, "param_name": param_name,
                "old_value": old_value, "new_value": new_value, "parms": before}

    def batch_set_parameters(self, node_paths: List[str], param_name: str,
                             value: Any = None, node_path: str = "",
                             parameters: Optional[Dict[str, Any]] = None
                             ) -> Tuple[bool, str]:
        """批量设置参数。支持两种形态（LLM 两种写法都常见，按文档二选一）：
        1) 多节点单参数：node_paths=[...], param_name="size", value=2.0
        2) 单节点多参数：node_path="/obj/geo1/box1", parameters={"sizex":2,"sizey":3}"""
        if hou is None:
            return False, "未检测到 Houdini API"

        # 形态 2 → 展开成多个 (path, name, value) 三元组，统一走同一条写入路径
        if parameters and isinstance(parameters, dict):
            single = node_path or (node_paths[0] if node_paths else "")
            if not single:
                return False, "使用 parameters={} 形式时必须同时提供 node_path"
            triples = [(single, k, v) for k, v in parameters.items()]
        elif node_paths and param_name and value is not None:
            triples = [(p, param_name, value) for p in node_paths]
        else:
            return False, ("参数不足：多节点单参数用 node_paths/param_name/value；"
                           "单节点多参数用 node_path/parameters")

        success = []
        failed = []

        for path, pname, pval in triples:
            node = hou.node(path)
            if not node:
                failed.append(f"{path}: 未找到")
                continue

            parm = node.parm(pname)
            if not parm:
                parm_tuple = node.parmTuple(pname)
                if parm_tuple is not None:
                    try:
                        vals = pval
                        if not isinstance(vals, (list, tuple)):
                            vals = [pval] * len(parm_tuple)   # 标量广播（size=2 → [2,2,2]）
                        if len(vals) != len(parm_tuple):
                            raise ValueError(
                                "参数 %s 需要 %d 个值，收到 %d 个"
                                % (pname, len(parm_tuple), len(vals)))
                        parm_tuple.set(list(vals))
                        success.append("%s.%s" % (node.name(), pname))
                    except Exception as e:
                        failed.append("%s.%s: %s" % (node.name(), pname, e))
                else:
                    failed.append("%s: 无参数 %s" % (node.name(), pname))
                continue

            try:
                parm.set(pval)
                success.append("%s.%s" % (node.name(), pname))
            except Exception as e:
                failed.append("%s.%s: %s" % (node.name(), pname, e))

        if not success and failed:
            return False, "全部失败: " + "; ".join(failed[:10])
        msg = "修改成功: %d 项" % len(success)
        if failed:
            msg += "\n失败: " + "; ".join(failed[:10])

        return True, msg

    @staticmethod
    def _value_matches(parm, current: Any, wanted: Any) -> bool:
        """数值按大小比（2、2.0、"2" 相同）；字符串比展开前和展开后的内容，菜单也认选项名，支持 * 和 ? 通配。"""
        if isinstance(current, (int, float)):
            try:
                return math.isclose(current, float(wanted), rel_tol=1e-6, abs_tol=1e-9)
            except (TypeError, ValueError):
                return parm.evalAsString() == str(wanted)
        texts = {str(current)}
        if isinstance(current, str):
            texts.add(parm.unexpandedString())
        wanted = str(wanted)
        if "*" in wanted or "?" in wanted:
            return any(fnmatch.fnmatchcase(t, wanted) for t in texts) or wanted in texts
        return wanted in texts

    def find_nodes_by_param(self, param_name: str, value: Any = None,
                            network_path: Optional[str] = None,
                            recursive: bool = True) -> Tuple[bool, str]:
        """按参数值搜索节点"""
        if hou is None:
            return False, "未检测到 Houdini API"

        if network_path:
            network = hou.node(network_path)
            if not network:
                return False, f"未找到网络: {network_path}"
        else:
            network = self._current_network() or hou.node('/obj')

        results = []

        def search_in(parent):
            for node in parent.children():
                parm = node.parm(param_name)
                if parm:
                    try:
                        parm_value = parm.eval()
                        hit = value is None or self._value_matches(parm, parm_value, value)
                    except Exception:            # 表达式本身有错的参数没有值可比
                        hit = False
                    if hit:
                        results.append(f"- {node.path()}: {param_name}={parm_value}")
                if recursive and hasattr(node, 'children'):
                    search_in(node)

        search_in(network)

        if results:
            header = f"找到 {len(results)} 个节点包含参数 '{param_name}'"
            if value is not None:
                header += f" = {value}"
            return True, header + ":\n" + "\n".join(results[:50])

        what = f" = {value}" if value is not None else ""
        return False, f"{network.path()} 下没有参数 '{param_name}'{what} 的节点"
