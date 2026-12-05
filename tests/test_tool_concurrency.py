# -*- coding: utf-8 -*-
"""同轮工具执行：连续只读并行、写入按序串行、同一 Bridge 通道排队。"""

import threading
import time

from houdini_agent.utils import tool_concurrency as tc


def test_groups_keep_order_and_isolate_writes():
    names = ["read_file", "web_search", "create_node", "get_node_parameters", "list_children",
             "execute_python", "grep_files"]
    assert tc.groups(names) == [[0, 1], [2], [3, 4], [5], [6]]


def test_run_parallel_app_side_serial_lanes():
    active = {"houdini": 0, "app": 0, "max_h": 0, "max_app": 0}
    lock = threading.Lock()
    order = []
    calls = [(0, "web_search"), (1, "read_file"), (2, "get_node_parameters"), (3, "list_children"),
             (4, "create_node"), (5, "grep_files")]

    def ex(i):
        name = dict(calls)[i]
        kind = "app" if tc.lane(name) is None else "houdini"
        with lock:
            active[kind] += 1
            active["max_" + ("h" if kind == "houdini" else "app")] = max(
                active["max_" + ("h" if kind == "houdini" else "app")], active[kind])
            order.append(("start", i))
        time.sleep(0.05)
        with lock:
            active[kind] -= 1
            order.append(("end", i))
        return i * 10

    t0 = time.monotonic()
    res = tc.run(calls, ex)
    assert res == {i: i * 10 for i in range(6)}
    assert active["max_app"] >= 2            # 联网 + 读文件同时跑
    assert active["max_h"] == 1              # 两个 Houdini 只读排队
    # 写操作在前面一组全部结束后才开始，结束后才轮到后面的
    s4, e4 = order.index(("start", 4)), order.index(("end", 4))
    assert all(order.index(("end", i)) < s4 for i in range(4))
    assert order.index(("start", 5)) > e4
    assert time.monotonic() - t0 < 0.3       # 串行要 0.3s


def test_unknown_tools_are_not_parallel():
    assert not tc.is_safe("meshy_text_to_3d") and not tc.is_safe("ue_execute_python")
    assert not tc.is_safe("import_3d_asset")          # 导入进场景仍然串行
    assert tc.lane("ue_list_actors") == "ue" and tc.lane("capture_viewport") == "houdini"


def test_meshy_job_list_matches_schema():
    from houdini_agent.meshy import schemas
    assert tc.MESHY_JOBS == schemas.NETWORK_TOOLS


def test_separate_meshy_calls_run_in_parallel_with_slot_limit():
    """同一轮里多次 Meshy 生成调用一起跑，同时最多 MESHY_SLOTS 个；之后的写操作等它们全部结束。"""
    n = tc.MESHY_SLOTS + 2
    calls = [(i, "meshy_image_to_3d") for i in range(n)] + [(n, "read_file"), (n + 1, "import_3d_asset")]
    lock = threading.Lock()
    st = {"meshy": 0, "max": 0}
    order = []

    def ex(i):
        name = dict(calls)[i]
        with lock:
            order.append(("start", i))
            if name.startswith("meshy_"):
                st["meshy"] += 1
                st["max"] = max(st["max"], st["meshy"])
        time.sleep(0.05)
        with lock:
            if name.startswith("meshy_"):
                st["meshy"] -= 1
            order.append(("end", i))
        return i

    assert tc.groups([nm for _, nm in calls]) == [list(range(n + 1)), [n + 1]]
    t0 = time.monotonic()
    assert tc.run(calls, ex) == {i: i for i in range(n + 2)}
    assert st["max"] == tc.MESHY_SLOTS
    assert time.monotonic() - t0 < 0.05 * n * 0.75   # 远快于逐个串行
    s_imp = order.index(("start", n + 1))
    assert all(order.index(("end", i)) < s_imp for i in range(n + 1))


def test_anthropic_tool_pairing_repaired():
    """tool_use 缺结果 / 结果被插话隔开 / 孤立结果：发请求前修好，不再 400。"""
    from houdini_agent.utils.ai_client_streaming import AIClientStreamingMixin as M
    msgs = [{"role": "user", "content": "hi"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": i, "function": {"name": "t", "arguments": "{}"}} for i in ("a", "b")]},
            {"role": "tool", "tool_call_id": "a", "content": "ra"},
            {"role": "user", "content": "插话"},
            {"role": "tool", "tool_call_id": "zz", "content": "orphan"},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "next"}]
    _, out = M._convert_messages_to_anthropic(msgs)
    u = out[2]["content"]
    assert [b.get("tool_use_id") for b in u[:2]] == ["a", "b"] and u[1]["is_error"]
    assert not any(b.get("tool_use_id") == "zz" for b in u if isinstance(b, dict))
    roles = [m["role"] for m in out]
    assert roles == ["user", "assistant", "user", "assistant", "user"]
