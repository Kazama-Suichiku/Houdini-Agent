# -*- coding: utf-8 -*-
"""同一轮里多个工具调用怎么执行（对齐 Claude Code）：

- 按原顺序切组：连续的「并发安全」（只读）调用合成一组并行跑；其余调用各自单独一组，严格按顺序串行。
  所以写操作永远不会和别的调用同时跑，也不会被挪到前面或后面。
- 同一组里，打到同一个外部进程的调用（Houdini Bridge / UE Bridge）按「通道」排队——
  Bridge 一次只处理一个请求，并发打进去只会收到 busy；App 侧的（联网、读文件、资产库…）完全并行。
"""

from __future__ import annotations

import concurrent.futures
import threading
from typing import Callable, Dict, List, Optional, Sequence, Tuple

MAX_WORKERS = 8

# 只读且可以和别的调用同时跑的工具。不在这里的一律当作可能有副作用，单独串行。
CONCURRENCY_SAFE = frozenset({
    # 联网 / 本机文件 / App 侧数据
    "web_search", "fetch_webpage", "execute_shell",          # execute_shell 沿用以前的并行行为
    "glob_files", "grep_files", "read_file", "list_directory", "read_image",
    "meshy_library_search", "meshy_library_view",
    "list_skills", "run_skill", "search_memory", "get_background_job",
    "list_checkpoints", "list_mcp_servers", "list_scheduled_tasks",
    "list_scene_panels", "get_scene_panel", "list_houdini_instances",
    # Houdini 只读
    "get_network_structure", "get_node_parameters", "list_children", "read_selection",
    "search_node_types", "find_nodes_by_param", "check_errors", "get_node_inputs",
    "get_node_positions", "list_network_boxes", "get_geometry_info", "read_node_code",
    "search_local_doc", "get_houdini_node_doc", "capture_viewport", "capture_houdini_window",
    # UE 只读
    "ue_status", "ue_get_editor_state", "ue_list_actors", "ue_get_actor", "ue_list_assets",
    "ue_get_asset", "ue_list_plugins", "ue_capture_viewport", "ue_probe_pixel", "ue_cpp_info",
    "ue_material_graph", "ue_material_node_types", "ue_blueprint_graph", "ue_blueprint_node_types",
    "ue_api_search", "ue_api_describe", "ue_api_categories",
})

# 不经过任何 Bridge、可以完全并行的（其余只读工具按名字归到 houdini / ue 通道）
_APP_SIDE = frozenset({
    "web_search", "fetch_webpage", "execute_shell",
    "glob_files", "grep_files", "read_file", "list_directory", "read_image",
    "meshy_library_search", "meshy_library_view",
    "list_skills", "run_skill", "search_memory", "get_background_job",
    "list_checkpoints", "list_mcp_servers", "list_scheduled_tasks",
    "list_scene_panels", "get_scene_panel", "list_houdini_instances",
})


def is_safe(name: str) -> bool:
    return name in CONCURRENCY_SAFE


def lane(name: str) -> Optional[str]:
    """同组里需要排队的通道；None = 不排队。"""
    if name in _APP_SIDE:
        return None
    return "ue" if name.startswith("ue_") else "houdini"


def groups(names: Sequence[str]) -> List[List[int]]:
    """按原顺序切组，返回下标列表：连续安全调用一组，不安全的各自一组。"""
    out: List[List[int]] = []
    for i, n in enumerate(names):
        if is_safe(n) and out and is_safe(names[out[-1][0]]):
            out[-1].append(i)
        else:
            out.append([i])
    return out


def run(calls: Sequence[Tuple[int, str]], execute: Callable[[int], object]) -> Dict[int, object]:
    """calls = [(下标, 工具名)]，execute(下标) 执行一个调用并返回结果。返回 {下标: 结果}。
    calls 按原顺序给；组内并行、通道内排队，组与组之间严格串行。"""
    results: Dict[int, object] = {}
    if not calls:
        return results
    names = [n for _, n in calls]
    locks = {"houdini": threading.Lock(), "ue": threading.Lock()}

    def one(k: int):
        idx, name = calls[k]
        lk = locks.get(lane(name) or "")
        if lk is None:
            return idx, execute(idx)
        with lk:
            return idx, execute(idx)

    for grp in groups(names):
        if len(grp) == 1:
            idx, res = one(grp[0])
            results[idx] = res
            continue
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(grp)),
                                                   thread_name_prefix="hagent-par") as pool:
            for idx, res in pool.map(one, grp):
                results[idx] = res
    return results
