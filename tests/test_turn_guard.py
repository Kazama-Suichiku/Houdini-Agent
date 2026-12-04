# -*- coding: utf-8 -*-
"""回合守卫：输出截断恢复 + 回合结束检查（干到一半就停）。"""
import threading

from houdini_agent.core import turn_guard as tg
from houdini_agent.core.permissions import classify_python, classify_shell
from houdini_agent.utils.ai_client_agent import AIClientAgentMixin


class _ScriptedAgent(AIClientAgentMixin):
    """按脚本逐轮返回模型输出的最小 agent loop 宿主。"""

    def _age_out_images(self, messages):
        return 0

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


def test_list_of_choices_is_a_question_not_an_announcement():
    # 实际误判：选项里的“我会用后台进程分块跑”被当成宣布下一步，模型被催着自己挑了一项做
    choice = ("你先看看。看完告诉我先做哪件：\n\n- 查黄带、棕色裸地这些地表问题；\n"
              "- 把 Houdini 里改好的内容导出到 UE（我会用后台进程分块跑，Houdini 不用开）。")
    assert not tg.announces_without_acting(choice)
    assert not tg.announces_without_acting(choice.replace("：\n\n", "：\n"))   # 引导句与列表同一段
    assert not tg.announces_without_acting("两种做法：\n1. 先烘焙\n2. 直接导出\n\n你想用哪种")
    # 引导句本身在宣布、列表是步骤：仍然要提醒
    assert tg.announces_without_acting("接下来我将：\n- 建地形\n- 散树")
    assert tg.announces_without_acting("地形好了。\n\n下一步我会做这些：\n\n1. 散树\n2. 加河流")
    # 列表汇报结果：不提醒
    assert not tg.announces_without_acting("完成了：\n- 地形 4 个节点\n- 散布 1200 棵树")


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


# ---------------- 工具返回图片：消息顺序 ----------------

class _ImageAgent(_ScriptedAgent):
    """read_image 之类返回图片的工具。"""

    def _exec(self, tool_name, **kwargs):
        self.executed.append((tool_name, kwargs))
        return {"success": True, "result": "image", "_viewport_image": "QUJD", "_image_media_type": "image/png"}

    def _is_anthropic_protocol(self, provider, model):
        return True

    def _build_image_block(self, b64, mt, anth):
        return {"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}}


def test_parallel_image_tools_keep_tool_results_adjacent():
    """3 个并行工具各返回一张图：tool 结果必须紧跟 assistant，图片统一放在所有结果之后。
    （插在中间会被 API 以 "tool_use ids were found without tool_result blocks" 拒绝。）"""
    calls = [{"id": "c%d" % i, "type": "function",
              "function": {"name": "read_image", "arguments": '{"path": "t%d.png"}' % i}} for i in range(3)]
    a = _ImageAgent([{"tools": calls}, {"text": "看完了"}])
    a.agent_loop_stream(
        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "看贴图"}],
        model="m", provider="claude_sub", max_iterations=4, enable_thinking=False,
        supports_vision=True, tools_override=[])
    second = a.requests[1]
    i = next(k for k, m in enumerate(second) if m.get("tool_calls"))
    assert [m.get("role") for m in second[i + 1:i + 4]] == ["tool", "tool", "tool"]
    img_msg = second[i + 4]
    assert img_msg["role"] == "user"
    assert sum(1 for p in img_msg["content"] if p.get("type") == "image") == 3


def test_sanitizer_moves_interleaved_messages_after_tool_results():
    from houdini_agent.utils.ai_client_context import AIClientContextMixin
    tc = [{"id": x, "type": "function", "function": {"name": "f", "arguments": "{}"}} for x in "abc"]
    msgs = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": tc},
        {"role": "tool", "tool_call_id": "a", "content": "1"},
        {"role": "user", "content": [{"type": "text", "text": "img a"}]},
        {"role": "tool", "tool_call_id": "b", "content": "2"},
        {"role": "user", "content": "steer"},
        {"role": "tool", "tool_call_id": "c", "content": "3"},
        {"role": "assistant", "content": "done"},
    ]
    out = AIClientContextMixin._group_tool_results(msgs)
    assert [m["role"] for m in out] == ["user", "assistant", "tool", "tool", "tool", "user", "user", "assistant"]
    assert [m.get("tool_call_id") for m in out[2:5]] == ["a", "b", "c"]
    assert out[5]["content"][0]["text"] == "img a" and out[6]["content"] == "steer"


def test_retry_notices_go_to_status_not_answer():
    """重试 / 失败提示不写进回复正文。"""
    import inspect
    from houdini_agent.utils.ai_client_agent import AIClientAgentMixin as M
    src = inspect.getsource(M)
    assert "on_content(f\"\n[连续出错" not in src and "on_content(\"\n[当前模型" not in src
    assert "on_content(f\"\n[服务端暂时不可用" not in src and "on_content(f\"\n[上下文超限" not in src
