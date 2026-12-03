# -*- coding: utf-8 -*-
"""预测下一句：清洗、过滤规则、跳过条件；斜杠命令解析（不依赖界面）。"""

from houdini_agent.core import prompt_suggestion as ps


def test_clean_strips_wrappers_and_labels():
    assert ps.clean("<suggestion>跑一下测试</suggestion>") == "跑一下测试"
    assert ps.clean("建议：推送") == "推送"
    assert ps.clean('"截图看看效果"') == "截图看看效果"
    assert ps.clean("<think>想想</think>继续") == "继续"


def test_accepts_natural_next_steps():
    for t in ("推送", "继续", "截图看看效果", "run the tests", "commit this", "/compact", "保存一下 hip 文件"):
        assert ps.reject_reason(t) is None, t


def test_rejects_bad_suggestions():
    cases = {
        "": "empty",
        "无": "meta_text",
        "（无建议）": "meta_text",
        "好": "too_few_words",
        "谢谢": "too_few_words",
        "看起来不错，谢谢你的帮助": "evaluative",
        "让我来检查一下场景": "claude_voice",
        "那法线贴图呢？": "question",
        "先截图。然后推送": "multiple_sentences",
        "**推送**": "has_formatting",
        "Answer: push it": "prefixed_label",
        "把整个场景重新做一遍然后再导出所有的资产到新的目录里面并且检查每一个节点的参数是否正确": "too_long",
    }
    for t, why in cases.items():
        assert ps.reject_reason(t) == why, (t, ps.reject_reason(t))


def test_skip_early_conversation_and_backoff():
    hist = [{"role": "user"}, {"role": "assistant"}]
    assert ps.skip_reason(hist, {}) == "early_conversation"
    hist += [{"role": "user"}, {"role": "assistant"}]
    assert ps.skip_reason(hist, {"unused": 0}) is None
    st = {"unused": ps.UNUSED_BACKOFF, "eligible": 0}
    runs = [ps.skip_reason(hist, st) is None for _ in range(ps.UNUSED_BACKOFF + 1)]
    assert runs.count(True) == 1                     # 连续没采纳后，N+1 轮只预测一次


def test_slash_parsing():
    from houdini_agent.ui.mixins.slash_mixin import ControllerSlashMixin

    class C(ControllerSlashMixin):
        _lang = "zh"
        calls = []

        def tr(self, s):
            return s

        def newSession(self):
            self.calls.append("new")

    c = C()
    assert c.isSlashCommand("/clear") and c.isSlashCommand("/new") and not c.isSlashCommand("/obj/geo1")
    assert c.runSlash("/new")["ok"] and c.calls == ["new"]
    assert c.runSlash("/plan 做地形") == {"ok": True, "ui": "mode:Plan", "send": "做地形"}
    assert c.runSlash("/rename")["keep"] == "/rename "
    r = c.runSlash("/meshy-3d-workflow 做一棵树")
    assert r["ok"] and "run_skill('meshy-3d-workflow')" in r["send"] and r["send"].startswith("做一棵树")
    assert c.runSlash("/nope")["ok"] is False
