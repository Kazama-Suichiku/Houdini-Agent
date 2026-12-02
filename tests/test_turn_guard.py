# -*- coding: utf-8 -*-
"""回合守卫：输出截断恢复 + 回合结束检查（干到一半就停）。"""
import threading

from houdini_agent.core import turn_guard as tg
from houdini_agent.core.permissions import classify_python, classify_shell
from houdini_agent.utils.ai_client_agent import AIClientAgentMixin


class _ScriptedAgent(AIClientAgentMixin):
    """按脚本逐轮返回模型输出的最小 agent loop 宿主。"""

    def __init__(self, rounds):
        self._stop_event = threading.Event()
        self._RE_CLEAN_PATTERNS = []
        self.rounds = list(rounds)
        self.requests = []          # 每轮请求时的 messages 快照
        self.executed = []
        self._tool_executor = self._exec

    def chat_stream(self, **kwargs):
        self.requests.append([dict(m) for m in kwargs.get("messages", [])])
        r = self.rounds.pop(0) if self.rounds else {"text": "done"}
        if r.get("text"):
            yield {"type": "content", "content": r["text"]}
        for tc in r.get("tools", []):
            yield {"type": "tool_call", "tool_call": tc}
        yield {"type": "done", "finish_reason": r.get("finish", "stop"), "usage": {}}

    def _exec(self, tool_name, **kwargs):
        self.executed.append((tool_name, kwargs))
        return {"success": True, "result": "ok"}

    def _strip_image_content(self, msgs, keep_recent_user=0):
        return 0

    def _sanitize_working_messages(self, msgs):
        return msgs

    def _estimate_messages_tokens(self, msgs, tools):
        return 0

    def _smart_compress_in_loop(self, msgs, *a, **k):
        return msgs

    def _ensure_tool_call_ids(self, calls):
        pass

    def is_reasoning_model(self, model):
        return False

    def uses_native_thinking(self, provider, model):
        return False

    def _compress_tool_result(self, name, result):
        return str(result.get("result", result))

    def _is_tool_success(self, result):
        return bool(result.get("success"))


def _tc(name, args):
    return {"id": "c_" + name, "type": "function", "function": {"name": name, "arguments": args}}


def _run(rounds, on_turn_end=None):
    a = _ScriptedAgent(rounds)
    res = a.agent_loop_stream(
        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "做个地形"}],
        model="m", provider="openai", max_iterations=12, enable_thinking=False,
        supports_vision=False, tools_override=[], on_turn_end=on_turn_end)
    return a, res


def _user_texts(msgs):
    return [m.get("content") for m in msgs if m.get("role") == "user" and isinstance(m.get("content"), str)]


# ---------------- 截断 ----------------

def test_truncated_text_resumes_instead_of_ending():
    a, res = _run([{"text": "先建立 heightfield，然后", "finish": "length"},
                   {"text": "完成了。"}])
    assert res["ok"] and len(a.requests) == 2
    assert any("token 上限" in t for t in _user_texts(a.requests[1]))


def test_truncated_tool_call_is_dropped_not_executed():
    broken = _tc("execute_python", '{"code": "import hou\\nfor i in range(')
    a, res = _run([{"text": "", "tools": [broken], "finish": "length"},
                   {"tools": [_tc("execute_python", '{"code": "print(1)"}')]},
                   {"text": "好了"}])
    assert a.executed == [("execute_python", {"code": "print(1)"})]
    assert any("工具调用里" in t for t in _user_texts(a.requests[1]))


def test_truncation_recovery_is_capped():
    rounds = [{"text": "x", "finish": "max_tokens"}] * 10
    a, res = _run(rounds)
    assert len(a.requests) == tg.MAX_TRUNCATION_RECOVERIES + 1


def test_valid_calls_run_when_only_trailing_call_cut():
    ok = _tc("get_network_structure", '{"network_path": "/obj"}')
    broken = dict(_tc("execute_python", '{"code": "x'), id="c_b")
    a, res = _run([{"tools": [ok, broken], "finish": "length"}, {"text": "完成"}])
    assert [n for n, _ in a.executed] == ["get_network_structure"]
    assert any("工具调用里" in t for t in _user_texts(a.requests[1]))


# ---------------- 回合结束检查 ----------------

def test_turn_end_hook_continues_loop():
    calls = []

    def on_end(text):
        calls.append(text)
        return "[系统] 继续" if len(calls) == 1 else None

    a, res = _run([{"text": "接下来我将创建地形节点。"}, {"text": "已经创建完毕。"}], on_end)
    assert res["ok"] and len(a.requests) == 2
    assert [c.strip() for c in calls] == ["接下来我将创建地形节点。", "已经创建完毕。"]
    assert "[系统] 继续" in _user_texts(a.requests[1])


def test_announce_detection():
    assert tg.announces_without_acting("网络已经检查完了。\n\n接下来我将创建 heightfield 节点并设置分辨率。")
    assert tg.announces_without_acting("Let me now build the terrain network.")
    assert tg.announces_without_acting("下一步：")
    assert not tg.announces_without_acting("地形已经完成，包含 4 个节点。")
    assert not tg.announces_without_acting("接下来我可以加侵蚀，要不要做？")
    assert not tg.announces_without_acting("需要我继续做 u5 吗")


def test_nudge_priority_and_background_note():
    m = tg.nudge_message("好的", pending_plan=["u4 散布"], pending_todos=["x"])
    assert "u4 散布" in m and "update_plan_step" in m
    m = tg.nudge_message("好的", pending_todos=["导出 JSON"])
    assert "导出 JSON" in m
    m = tg.nudge_message("渲染已在后台跑，接下来我会等它完成。", bg_running=["karma 渲染"])
    assert "karma 渲染" in m and "自动通知" in m
    assert tg.nudge_message("全部完成。") is None


def test_split_broken_tool_calls():
    ok, broken = tg.split_broken_tool_calls([_tc("a", '{"x": 1}'), _tc("b", '{"x": ')])
    assert [c["function"]["name"] for c in ok] == ["a"] and broken == ["b"]


# ---------------- 拦截文本 ----------------

def test_denial_says_not_run_and_points_to_alternative():
    m = classify_python("open('C:/a.txt', 'w').write('x')")
    assert "没有执行" in m and "write_file" in m and "继续" in m and "手动运行" not in m
    m = classify_shell('python -c "import pathlib; pathlib.Path(\'a\').write_text(\'x\')"')
    assert "没有执行" in m and "write_file" in m
    m = classify_python("import subprocess")
    assert "execute_shell" in m
    m = classify_python("hou.hipFile.save('x')")
    assert "save_hip" in m
