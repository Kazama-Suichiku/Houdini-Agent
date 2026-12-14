# -*- coding: utf-8 -*-
"""同一轮里多个工具调用怎么执行（对齐 Claude Code）：

- 每次调用按「工具 + 这次的参数」判断能不能和别的调用同时跑（is_safe）：
  内置的只读工具；只读的 Shell 命令（看 command 本身，不是整个 execute_shell）；explore 子代理；
  声明了 readOnlyHint 的外部 MCP 工具；插件在工具模块里用 PARALLEL 声明的工具（Unity、Unreal…）。
  其余一律当作可能有副作用。
- 按原顺序切组：连续的可并行调用合成一组并行跑；其余调用各自单独一组，严格按顺序串行。
  所以写操作永远不会和别的调用同时跑，也不会被挪到前面或后面。
- Meshy 生成任务（图生 3D、生图、重拓扑、绑定、套动作…）虽然有副作用，但只打 Meshy 云端、互不依赖、
  不碰场景，也归入可并行：同一轮里连续几次生成一起提交，不再一个等完才提交下一个。
- 打到同一个外部进程的调用按「通道」排队（lane）：Houdini Bridge、每个软件插件（Unity、Unreal…）、
  每个外部 MCP 服务器一次只处理一个请求；Meshy 通道最多同时 MESHY_SLOTS 个。通道是进程级的，
  主对话、子代理、后台任务同时打同一个软件也会排队，不会互相顶成 busy。App 侧的（联网、读文件…）完全并行。
- 模型还在输出时就先跑（EarlyRunner）：本轮开头连续的可并行调用，每个一生成完就提交；
  遇到第一个不能并行的调用就不再提前执行，剩下的等输出结束后按上面的规则执行。
"""

from __future__ import annotations

import concurrent.futures
import re
import shlex
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

MAX_WORKERS = 10         # 一组里同时跑的调用数（与 Claude Code 默认一致）
MESHY_SLOTS = 4          # 同时在跑的 Meshy 生成调用数（单个调用自己的 count 变体另算）

# 调 Meshy 云端的工具（与 meshy.schemas.NETWORK_TOOLS 一致，测试里校验）：有副作用但彼此独立
MESHY_JOBS = frozenset({
    "meshy_image_to_3d", "meshy_multi_image_to_3d", "meshy_text_to_image",
    "meshy_image_to_image", "meshy_retexture",
    "meshy_remesh", "meshy_rig", "meshy_animate", "meshy_balance",
})

# App 侧只读工具：不经过任何 Bridge，完全并行
APP_SAFE = frozenset({
    "web_search", "fetch_webpage",
    "glob_files", "grep_files", "read_file", "list_directory", "read_image",
    "meshy_library_search", "meshy_library_view",
    "list_skills", "run_skill", "search_memory", "get_background_job",
    "list_checkpoints", "connectors_status", "list_plugins", "search_plugins", "list_scheduled_tasks",
    "list_scene_panels", "get_scene_panel", "list_houdini_instances",
})

# Houdini 只读工具：走 Houdini 通道排队
HOUDINI_SAFE = frozenset({
    "get_network_structure", "get_node_parameters", "list_children", "read_selection",
    "search_node_types", "find_nodes_by_param", "check_errors", "get_node_inputs",
    "get_node_positions", "list_network_boxes", "get_geometry_info", "read_node_code",
    "search_local_doc", "get_houdini_node_doc", "capture_viewport", "capture_houdini_window",
})

# ───────────────────────── Shell 命令只读判断 ─────────────────────────

# 只读的命令（取第一个词，去掉路径和 .exe）。拿不准的一律不算。
_SHELL_READ = frozenset({
    "ls", "dir", "cat", "type", "head", "tail", "more", "grep", "egrep", "rg", "findstr", "wc", "echo",
    "pwd", "where", "which", "whoami", "hostname", "tree", "stat", "file", "du", "df", "sort", "uniq",
    "cut", "diff", "md5sum", "sha1sum", "sha256sum", "nvidia-smi", "tasklist", "ver", "uname", "env",
    "printenv", "realpath", "dirname", "basename", "true",
})
_GIT_READ = frozenset({"status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame",
                       "describe", "shortlog", "cat-file", "reflog"})
_GIT_LIST_FLAGS = {          # 不带名字时只列出的子命令
    "branch": {"-a", "-r", "-v", "-vv", "--all", "--remotes", "--list", "--show-current", "--no-color"},
    "tag": {"-l", "--list", "-n"},
    "remote": {"-v", "--verbose"},
    "stash": {"list"},
}
_PIP_READ = frozenset({"list", "show", "freeze", "check", "--version", "-V"})
_SPLIT = re.compile(r"\|\||&&|[|&;]")
_UNSAFE_CHARS = (">", "`", "$(", "\n", "\r", "^")


def _words(seg: str) -> List[str]:
    try:
        return shlex.split(seg, posix=False)
    except ValueError:
        return []


def _segment_readonly(seg: str) -> bool:
    w = _words(seg.strip())
    if not w:
        return False
    cmd = re.split(r"[\\/]", w[0].strip('"\''))[-1].lower()
    if cmd.endswith(".exe"):
        cmd = cmd[:-4]
    args = [a.strip('"\'') for a in w[1:]]
    if cmd == "git":
        sub = next((a for a in args if not a.startswith("-")), "")
        if sub in _GIT_READ:
            return True
        rest = args[args.index(sub) + 1:] if sub in args else []
        allowed = _GIT_LIST_FLAGS.get(sub)
        return allowed is not None and all(a in allowed for a in rest)
    if cmd in ("pip", "pip3"):
        return bool(args) and args[0] in _PIP_READ
    if cmd in ("python", "python3", "hython", "ffmpeg", "ffprobe", "node", "npm", "husk"):
        return args in (["--version"], ["-V"], ["-version"])
    if cmd == "find":        # Unix find：不能带会改文件 / 跑命令的动作；Windows find 是文本搜索
        return not any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls")
                       for a in args)
    if cmd == "sed":
        return not any(a == "-i" or a.startswith("-i") or a.startswith("--in-place") for a in args)
    if cmd == "sort":
        return not any(a == "-o" or a.startswith("--output") for a in args)
    return cmd in _SHELL_READ


def shell_readonly(command: Any) -> bool:
    """execute_shell 的 command 是否只读：每一段（| && || ; & 隔开）都是已知只读命令，且没有重定向写文件。"""
    if not isinstance(command, str) or not command.strip():
        return False
    if any(c in command for c in _UNSAFE_CHARS):
        return False
    segs = _SPLIT.split(command)
    return all(s.strip() and _segment_readonly(s) for s in segs)


# ───────────────────────── 插件 / MCP 声明 ─────────────────────────

_plugin_cache: Dict[str, Any] = {"gen": None, "owner": {}}
_plugin_lock = threading.Lock()


def _plugin_of(name: str) -> Tuple[Optional[str], Any]:
    """工具属于哪个内置插件，以及它的工具模块；不是插件工具返回 (None, None)。"""
    try:
        from houdini_agent import plugins
    except Exception:
        return None, None
    gen = plugins.generation()
    with _plugin_lock:
        if _plugin_cache["gen"] != gen:
            _plugin_cache.update(gen=gen, owner={})
        owner = _plugin_cache["owner"]
        if name not in owner:
            try:
                owner[name] = plugins.owner_of(name)
            except Exception:
                owner[name] = None
        pid = owner[name]
    return (pid, plugins.tool_module(pid)) if pid else (None, None)


def _mcp_server(name: str) -> Optional[str]:
    try:
        from houdini_agent.core.app_tools import mcp_external
        return mcp_external.server_of(name)
    except Exception:
        return None


def _mcp_read_only(name: str) -> bool:
    try:
        from houdini_agent.core.app_tools import mcp_external
        return mcp_external.is_read_only(name)
    except Exception:
        return False


# ───────────────────────── 判断与通道 ─────────────────────────

def is_safe(name: str, args: Optional[dict] = None) -> bool:
    """这次调用能不能和同组别的调用同时跑：只读，或互相独立的 Meshy 云端任务。"""
    args = args if isinstance(args, dict) else {}
    if name in APP_SAFE or name in HOUDINI_SAFE or name in MESHY_JOBS:
        return True
    if name == "execute_shell":
        return shell_readonly(args.get("command"))
    if name == "run_subagent":
        return (args.get("subagent_type") or "explore") == "explore"
    if name.startswith("mcp__"):
        return _mcp_read_only(name)
    _pid, mod = _plugin_of(name)
    if mod is None:
        return False
    par = getattr(mod, "PARALLEL", None)
    if callable(par):
        try:
            return bool(par(name, args))
        except Exception:
            return False
    return name in (par or ())


def lane(name: str) -> Optional[Tuple[str, int]]:
    """需要排队 / 限流的通道 (名字, 同时几个)；None = 不排队。"""
    if name in APP_SAFE or name in ("execute_shell", "run_subagent"):
        return None
    if name in MESHY_JOBS:
        return ("meshy", MESHY_SLOTS)
    if name in HOUDINI_SAFE:
        return ("houdini", 1)
    if name.startswith("mcp__"):
        return ("mcp:%s" % (_mcp_server(name) or name), 1)
    pid, mod = _plugin_of(name)
    if pid:
        return (pid, int(getattr(mod, "LANE_SLOTS", 1) or 1))
    return ("houdini", 1)


_lanes: Dict[str, threading.Semaphore] = {}
_lanes_lock = threading.Lock()


def _lane_sem(ln: Optional[Tuple[str, int]]) -> Optional[threading.Semaphore]:
    if ln is None:
        return None
    with _lanes_lock:
        sem = _lanes.get(ln[0])
        if sem is None:
            sem = _lanes[ln[0]] = threading.Semaphore(max(1, ln[1]))
        return sem


def _run_in_lane(name: str, fn: Callable[[], object]) -> object:
    sem = _lane_sem(lane(name))
    if sem is None:
        return fn()
    with sem:
        return fn()


def groups(safe: Sequence[bool]) -> List[List[int]]:
    """按原顺序切组，返回下标列表：连续可并行的调用一组，不能并行的各自一组。"""
    out: List[List[int]] = []
    for i, s in enumerate(safe):
        if s and out and safe[out[-1][0]]:
            out[-1].append(i)
        else:
            out.append([i])
    return out


Call = Tuple[int, str, dict]     # (下标, 工具名, 参数)


def run(calls: Sequence[Call], execute: Callable[[int], object]) -> Dict[int, object]:
    """calls 按原顺序给；execute(下标) 执行一个调用并返回结果。返回 {下标: 结果}。
    组内并行、通道内排队，组与组之间严格串行。"""
    results: Dict[int, object] = {}
    if not calls:
        return results
    safe = [is_safe(n, a) for _, n, a in calls]

    def one(k: int):
        idx, name, _a = calls[k]
        return idx, _run_in_lane(name, lambda: execute(idx))

    for grp in groups(safe):
        if len(grp) == 1:
            idx, res = one(grp[0])
            results[idx] = res
            continue
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(grp)),
                                                   thread_name_prefix="hagent-par") as pool:
            for idx, res in pool.map(one, grp):
                results[idx] = res
    return results


class EarlyRunner:
    """模型还在输出时先跑工具（对齐 Claude Code 的流式工具执行）。

    offer() 按生成顺序喂每个已完整的调用：只要到目前为止的调用都能并行，这个调用就立刻提交；
    第一个不能并行的调用出现后关闭，之后的调用（包括它）留给输出结束后的 run()。
    提前执行的只有可并行（只读 / Meshy 任务）的调用，所以本轮请求出错重试时作废它们的结果也不会留下改动。
    """

    def __init__(self, execute: Callable[[str, dict], object]):
        self._execute = execute
        self._pool: Optional[concurrent.futures.ThreadPoolExecutor] = None
        self._futures: Dict[Any, concurrent.futures.Future] = {}
        self.open = True

    def offer(self, key: Any, name: str, args: Optional[dict], run_now: bool = True) -> bool:
        """key 标识这次调用；args=None 表示参数没解析出来（关闭）；run_now=False 表示这次调用不用真的执行
        （去重命中等），只参与判断。返回这次调用是否还在开头的可并行段里（是则已提交，或无需执行）。"""
        if not self.open:
            return False
        if args is None or not is_safe(name, args):
            self.open = False
            return False
        if run_now:
            if self._pool is None:
                self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS,
                                                                   thread_name_prefix="hagent-early")
            self._futures[key] = self._pool.submit(_run_in_lane, name, lambda: self._execute(name, args))
        return True

    def collect(self) -> Dict[Any, object]:
        """等提前执行的调用全部结束，返回 {key: 结果}。"""
        self.open = False
        out = {k: f.result() for k, f in self._futures.items()}
        self._futures = {}
        self._shutdown()
        return out

    def abandon(self) -> None:
        """不再等结果（用户停止时）：没开始的取消，在跑的自己按停止收尾。"""
        self.open = False
        self._futures = {}
        self._shutdown()

    def _shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
