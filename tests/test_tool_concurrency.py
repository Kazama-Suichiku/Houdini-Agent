# -*- coding: utf-8 -*-
"""同轮工具执行：按工具+参数判断可并行、写入按序串行、同一软件通道排队、边输出边执行。"""

import threading
import time

from houdini_agent.utils import tool_concurrency as tc


def _calls(names):
    return [(i, n, {}) for i, n in enumerate(names)]


def test_groups_keep_order_and_isolate_writes():
    names = ["read_file", "web_search", "create_node", "get_node_parameters", "list_children",
             "execute_python", "grep_files"]
    assert tc.groups([tc.is_safe(n) for n in names]) == [[0, 1], [2], [3, 4], [5], [6]]


def test_run_parallel_app_side_serial_lanes():
    active = {"houdini": 0, "app": 0, "max_h": 0, "max_app": 0}
    lock = threading.Lock()
    order = []
    calls = _calls(["web_search", "read_file", "get_node_parameters", "list_children", "create_node", "grep_files"])
    names = {i: n for i, n, _ in calls}

    def ex(i):
        kind = "app" if tc.lane(names[i]) is None else "houdini"
        mk = "max_" + ("h" if kind == "houdini" else "app")
        with lock:
            active[kind] += 1
            active[mk] = max(active[mk], active[kind])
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
    assert tc.lane("ue_list_actors") == ("unreal", 1) and tc.lane("capture_viewport") == ("houdini", 1)


def test_shell_parallel_only_for_readonly_commands():
    ro = ["git status", "git log --oneline -5 | head -3", "dir /b", "pip list", "python --version",
          "grep -rn foo src && wc -l a.txt", "git branch -a", "find . -name *.hip", "type a.txt"]
    rw = ["git commit -m x", "git branch new-feature", "echo hi > a.txt", "pip install x", "python run.py",
          "rm -rf x", "find . -delete", "sed -i s/a/b/ f", "ls; del a.txt", "dir & mkdir x", "",
          "powershell -Command Get-ChildItem", "echo `whoami`", "hython script.py"]
    for c in ro:
        assert tc.is_safe("execute_shell", {"command": c}), c
    for c in rw:
        assert not tc.is_safe("execute_shell", {"command": c}), c
    assert not tc.is_safe("execute_shell")
    assert tc.lane("execute_shell") is None


def test_subagent_parallel_only_for_explore():
    assert tc.is_safe("run_subagent", {"prompt": "x"})
    assert tc.is_safe("run_subagent", {"prompt": "x", "subagent_type": "explore"})
    assert not tc.is_safe("run_subagent", {"prompt": "x", "subagent_type": "general"})


def test_unity_plugin_declares_parallel_reads():
    from houdini_agent.plugins.unity import agent_tools as ut
    assert ut.PARALLEL <= ut.READONLY
    for n in ("unity_list_objects", "unity_get_asset", "unity_read_console", "unity_shader_info", "unity_ui_inspect"):
        assert tc.is_safe(n), n
    for n in ("unity_select_objects", "unity_compile", "unity_play", "unity_animation_sample",
              "unity_timeline_preview", "unity_execute_csharp"):
        assert not tc.is_safe(n), n
    assert tc.lane("unity_list_objects") == ("unity", 1)


def test_unreal_parallel_is_subset_of_readonly():
    from houdini_agent.plugins.unreal import agent_tools as ua
    assert ua.PARALLEL <= ua.READONLY
    assert not tc.is_safe("ue_select_actors") and not tc.is_safe("ue_play")


def test_mcp_tools_follow_read_only_hint(monkeypatch):
    from houdini_agent.core.app_tools import mcp_external as mx
    monkeypatch.setitem(mx._name_map, "mcp__blender__get_scene", ("blender", "get_scene"))
    monkeypatch.setitem(mx._name_map, "mcp__blender__exec", ("blender", "exec"))
    monkeypatch.setattr(mx, "_read_only", {"mcp__blender__get_scene"})
    assert tc.is_safe("mcp__blender__get_scene") and not tc.is_safe("mcp__blender__exec")
    assert tc.lane("mcp__blender__get_scene") == ("mcp:blender", 1)


def test_lanes_are_shared_across_threads():
    """主对话和子代理同时打 Houdini：通道是进程级的，仍然一次一个。"""
    st = {"n": 0, "max": 0}
    lock = threading.Lock()

    def ex(i):
        with lock:
            st["n"] += 1
            st["max"] = max(st["max"], st["n"])
        time.sleep(0.03)
        with lock:
            st["n"] -= 1
        return i

    ths = [threading.Thread(target=tc.run, args=(_calls(["get_node_parameters", "list_children"]), ex))
           for _ in range(3)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    assert st["max"] == 1


def test_early_runner_starts_safe_prefix_only():
    started = []
    ev = threading.Event()

    def ex(name, args):
        started.append(name)
        ev.wait(1)
        return {"success": True, "result": name}

    r = tc.EarlyRunner(ex)
    assert r.offer("a", "read_file", {"path": "x"})
    assert r.offer("b", "get_node_parameters", {"node_path": "/obj"})
    assert r.offer("c", "list_children", {}, run_now=False)     # 去重命中：留在可并行段里但不执行
    assert not r.offer("d", "create_node", {})                     # 写操作：关闭
    assert not r.offer("e", "read_file", {})                       # 之后的只读也不再提前跑
    time.sleep(0.05)
    assert sorted(started) == ["get_node_parameters", "read_file"]   # 输出还没结束就已经在跑
    ev.set()
    res = r.collect()
    assert set(res) == {"a", "b"} and res["a"]["result"] == "read_file"


def test_early_runner_closes_on_unparsed_args():
    r = tc.EarlyRunner(lambda n, a: {})
    assert not r.offer("a", "read_file", None)
    assert not r.offer("b", "read_file", {})
    assert r.collect() == {}


def test_meshy_job_list_matches_schema():
    from houdini_agent.meshy import schemas
    assert tc.MESHY_JOBS == schemas.NETWORK_TOOLS


def test_separate_meshy_calls_run_in_parallel_with_slot_limit():
    """同一轮里多次 Meshy 生成调用一起跑，同时最多 MESHY_SLOTS 个；之后的写操作等它们全部结束。"""
    n = tc.MESHY_SLOTS + 2
    calls = _calls(["meshy_image_to_3d"] * n + ["read_file", "import_3d_asset"])
    names = {i: nm for i, nm, _ in calls}
    lock = threading.Lock()
    st = {"meshy": 0, "max": 0}
    order = []

    def ex(i):
        name = names[i]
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

    assert tc.groups([tc.is_safe(nm, a) for _, nm, a in calls]) == [list(range(n + 1)), [n + 1]]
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


def _openai_stream(chunks):
    """用假的 SSE 响应跑 OpenAI 兼容流，返回产出的事件列表。"""
    import json as _json
    from houdini_agent.utils.ai_client_providers import AIClientProvidersMixin
    from houdini_agent.utils.ai_client_streaming import AIClientStreamingMixin

    lines = b"".join(b"data: " + _json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"

    class _Resp:
        status_code = 200
        encoding = "utf-8"
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def iter_content(self, chunk_size=1024, decode_unicode=False):
            yield lines

    class _Session:
        def post(self, url, json=None, headers=None, **kw):
            return _Resp()

    class _Client(AIClientProvidersMixin, AIClientStreamingMixin):
        def __init__(self):
            self._http_session = _Session()
            self._max_retries = 1
            self._chunk_timeout = 10
            self._stop_event = threading.Event()
        def _get_api_key(self, provider): return "sk-test"
        def _get_api_url(self, provider, model): return "https://relay.example.com/v1/chat/completions"
        def _is_anthropic_protocol(self, provider, model): return False
        def _sub_kind(self, provider): return None

    return list(_Client().chat_stream(messages=[{"role": "user", "content": "hi"}], model="gpt-x",
                                      provider="custom", temperature=0.2))


def _tc_delta(idx, name=None, args="", cid=None):
    tc = {"index": idx, "function": {"arguments": args}}
    if name:
        tc["function"]["name"] = name
    if cid:
        tc["id"] = cid
    return {"choices": [{"delta": {"tool_calls": [tc]}}]}


def test_openai_stream_emits_each_call_as_soon_as_the_next_starts():
    ev = _openai_stream([
        _tc_delta(0, "read_file", '{"path":', "c0"), _tc_delta(0, args=' "a.txt"}'),
        _tc_delta(1, "list_children", '{"node_path"', "c1"), _tc_delta(1, args=': "/obj"}'),
        _tc_delta(2, "create_node", '{}', "c2"),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ])
    kinds = [(e["type"], (e.get("tool_call") or {}).get("id")) for e in ev if e["type"] in ("tool_call", "tool_args_delta", "done")]
    # 第 0 个调用在第 1 个调用的参数还没流完时就已发出；第 1 个在第 2 个开始时发出
    i0 = kinds.index(("tool_call", "c0"))
    i1 = kinds.index(("tool_call", "c1"))
    assert i0 < i1 < kinds.index(("tool_call", "c2")) < kinds.index(("done", None))
    later_deltas = [k for k in kinds[i0 + 1:i1] if k[0] == "tool_args_delta"]
    assert len(later_deltas) == 2                                    # c1 的两段参数都在 c0 发出之后
    calls = [e["tool_call"] for e in ev if e["type"] == "tool_call"]
    assert [c["id"] for c in calls] == ["c0", "c1", "c2"]            # 每个只发一次、顺序不变
    assert calls[0]["function"]["arguments"] == '{"path": "a.txt"}'


def test_openai_stream_joined_args_still_split_at_end():
    ev = _openai_stream([
        _tc_delta(0, "read_file", '{"path": "a"}{"path": "b"}', "c0"),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ])
    calls = [e["tool_call"] for e in ev if e["type"] == "tool_call"]
    assert [c["function"]["arguments"] for c in calls] == ['{"path": "a"}', '{"path": "b"}']


def test_openai_stream_incomplete_call_waits_for_the_end():
    """参数不是合法 JSON 的调用不提前发出（可能是代理拼接，等结尾统一修复）。"""
    ev = _openai_stream([
        _tc_delta(0, "read_file", '{"path": "a"}{"path": "b"}', "c0"),
        _tc_delta(1, "grep_files", '{"pattern": "x"}', "c1"),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ])
    calls = [e["tool_call"] for e in ev if e["type"] == "tool_call"]
    assert [c["function"]["arguments"] for c in calls] == ['{"path": "a"}', '{"path": "b"}', '{"pattern": "x"}']
