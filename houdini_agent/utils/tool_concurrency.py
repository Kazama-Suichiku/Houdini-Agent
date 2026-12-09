# -*- coding: utf-8 -*-
"""同一轮里多个工具调用怎么执行（对齐 Claude Code）：

- 按原顺序切组：连续的「并发安全」（只读）调用合成一组并行跑；其余调用各自单独一组，严格按顺序串行。
  所以写操作永远不会和别的调用同时跑，也不会被挪到前面或后面。
- Meshy 生成任务（图生 3D、生图、重拓扑、绑定、套动作…）虽然有副作用，但只打 Meshy 云端、互不依赖、
  不碰场景，也归入可并行：同一轮里连续几次生成一起提交，不再一个等完才提交下一个。
- 同一组里，打到同一个外部进程的调用（Houdini Bridge / UE Bridge）按「通道」排队——
  Bridge 一次只处理一个请求，并发打进去只会收到 busy；Meshy 通道最多同时 MESHY_SLOTS 个调用，
  免得一轮里几十个任务把额度和 Meshy 的并发上限一下打满；App 侧的（联网、读文件、资产库…）完全并行。
"""

from __future__ import annotations

import concurrent.futures
import threading
from typing import Callable, Dict, List, Optional, Sequence, Tuple

MAX_WORKERS = 8
MESHY_SLOTS = 4          # 同一轮里同时在跑的 Meshy 生成调用数（单个调用自己的 count 变体另算）

# 调 Meshy 云端的工具（与 meshy.schemas.NETWORK_TOOLS 一致，测试里校验）：有副作用但彼此独立
MESHY_JOBS = frozenset({
    "meshy_image_to_3d", "meshy_multi_image_to_3d", "meshy_text_to_image",
    "meshy_image_to_image", "meshy_retexture",
    "meshy_remesh", "meshy_rig", "meshy_animate", "meshy_balance",
})

# 只读且可以和别的调用同时跑的工具。不在这里的一律当作可能有副作用，单独串行。
CONCURRENCY_SAFE = frozenset({
    # 联网 / 本机文件 / App 侧数据
    "web_search", "fetch_webpage", "execute_shell",          # execute_shell 沿用以前的并行行为
    "glob_files", "grep_files", "read_file", "list_directory", "read_image",
    "meshy_library_search", "meshy_library_view",
    "list_skills", "run_skill", "search_memory", "get_background_job",
    "list_checkpoints", "connectors_status", "list_plugins", "search_plugins", "list_scheduled_tasks",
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
    "list_checkpoints", "connectors_status", "list_plugins", "search_plugins", "list_scheduled_tasks",
    "list_scene_panels", "get_scene_panel", "list_houdini_instances",
})


def is_safe(name: str) -> bool:
    """能和同组别的调用同时跑：只读工具，或互相独立的 Meshy 云端任务。"""
    return name in CONCURRENCY_SAFE or name in MESHY_JOBS


def lane(name: str) -> Optional[str]:
    """同组里需要排队 / 限流的通道；None = 不排队。"""
    if name in _APP_SIDE:
        return None
    if name in MESHY_JOBS:
        return "meshy"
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
    calls 按原顺序给；组内并行、通道内排队（Meshy 通道限流），组与组之间严格串行。"""
    results: Dict[int, object] = {}
    if not calls:
        return results
    names = [n for _, n in calls]
    locks = {"houdini": threading.Semaphore(1), "ue": threading.Semaphore(1),
             "meshy": threading.Semaphore(MESHY_SLOTS)}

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
