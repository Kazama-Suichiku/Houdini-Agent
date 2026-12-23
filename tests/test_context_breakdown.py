# -*- coding: utf-8 -*-
"""上下文构成对齐 Claude Code /context：系统工具与 MCP 工具分开；Skills 数是可用 Skill 数、
大小是系统提示词里的 Skill 路由与清单（不和系统提示词重复计）；记忆文件数与其大小同口径；没有「自定义智能体」。"""

import pytest

pytest.importorskip("PySide6")


class FakeClient:
    def _estimate_messages_tokens(self, msgs, tools):
        return 100 * len(msgs)


class FakeSession:
    def __init__(self, sys_prompt):
        self.system_prompt = sys_prompt
        self.client = FakeClient()
        self.active_hip = ""
        self.last_recalled = 0

    def build_messages(self, _):
        return [{"role": "user", "content": "hi"}]

    def context_block(self, memory):
        return "memory index text"


def _tool(name):
    return {"type": "function", "function": {"name": name, "description": "d" * 50, "parameters": {}}}


def test_breakdown_categories(monkeypatch):
    from houdini_agent.core import system_prompt as sp
    from houdini_agent.skills import _load_all, _registry
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    _load_all()
    skills_text = sp._routes_text() + "\n" + sp._other_skills_text()
    c = Controller(ChatModel())
    c._session = FakeSession("BASE PROMPT\n" + skills_text)
    monkeypatch.setattr(c, "_active_tools_for_context",
                        lambda: [_tool("create_node"), _tool("run_skill"), _tool("mcp__github__search")])
    monkeypatch.setattr(c, "_history_ctx", lambda: 0)
    bd = c._estimate_breakdown()
    assert bd["n_system_tools"] == 2 and bd["n_mcp_tools"] == 1
    assert bd["system_tools"] > bd["mcp_tools"] > 0
    assert bd["n_skills"] == len(_registry) >= 30
    assert bd["skills"] > 0
    # Skill 清单从系统提示词里扣出来，两者相加 ≈ 整个系统提示词
    total_chars = len("BASE PROMPT\n" + skills_text)
    assert abs((bd["system_prompt"] + bd["skills"]) - total_chars // 3) <= 2
    assert "n_agents" not in bd and "n_tools" not in bd

    st = c.tokenStats()
    assert st["bd_systools_n"] == 2 and st["bd_mcp_n"] == 1 and st["bd_skills_n"] == len(_registry)
    assert "bd_tools" not in st and "bd_agents_n" not in st
    assert st["ctx_used"] == sum(bd[k] for k in ("messages", "system_prompt", "system_tools", "mcp_tools",
                                                  "skills", "memory_files"))


def test_breakdown_during_turn_puts_growth_in_messages():
    """回合进行中：上下文按最近一次请求的真实用量走，多出来的部分算进「消息」，其余分项不变。"""
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    c._session = FakeSession("BASE PROMPT " * 300)
    before = c.tokenStats()
    c._ctx_live = 250_000
    now = c.tokenStats()
    assert now["ctx_used"] == now["ctx_actual"] == 250_000
    assert now["bd_messages"] > before["bd_messages"]
    for k in ("bd_system", "bd_systools", "bd_skills", "bd_memory"):
        assert now[k] == before[k]
