# -*- coding: utf-8 -*-
"""web_search：已登录 Claude 订阅时走服务端搜索（带出处摘要 + 来源），否则 / 失败时回退 Brave → DuckDuckGo。"""

from houdini_agent.utils.web_searcher import WebSearcher

SAMPLE = {"content": [
    {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "houdini 21 release"}},
    {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [
        {"type": "web_search_result", "url": "https://www.sidefx.com/a", "title": "Houdini 21", "page_age": "2026-07-01"},
        {"type": "web_search_result", "url": "https://www.sidefx.com/b", "title": "Release notes"},
        {"type": "web_search_result", "url": "https://www.sidefx.com/a", "title": "dup"},
    ]},
    {"type": "text", "text": "Houdini 21.0 was released in July 2026",
     "citations": [{"type": "web_search_result_location", "url": "https://www.sidefx.com/a", "cited_text": "..."}]},
    {"type": "text", "text": "."},
]}


def _fresh():
    WebSearcher._search_cache.clear()
    return WebSearcher()


def test_parse_summary_with_citations_and_deduped_sources():
    r = WebSearcher._parse_claude_search(SAMPLE, 5)
    assert r["success"] and r["source"].startswith("Claude")
    assert r["summary"] == "Houdini 21.0 was released in July 2026 [https://www.sidefx.com/a]."
    assert [x["url"] for x in r["results"]] == ["https://www.sidefx.com/a", "https://www.sidefx.com/b"]
    assert r["results"][0]["snippet"] == "发布于 2026-07-01"


def test_search_error_block_is_failure():
    data = {"content": [{"type": "web_search_tool_result", "tool_use_id": "s1",
                         "content": {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}}]}
    r = WebSearcher._parse_claude_search(data, 5)
    assert not r["success"] and r["error"] == "max_uses_exceeded"


def test_not_logged_in_falls_back_to_brave_silently(monkeypatch):
    ws = _fresh()
    monkeypatch.setattr(WebSearcher, "_claude_sub", staticmethod(lambda: None))
    monkeypatch.setattr(ws, "_search_brave", lambda q, n, t: {"success": True, "source": "Brave", "results": [
        {"title": "t", "url": "https://x", "snippet": "s"}]})
    r = ws.search("houdini", 5)
    assert r["source"] == "Brave"


def test_claude_failure_falls_back_and_reports(monkeypatch):
    ws = _fresh()
    monkeypatch.setattr(ws, "_search_claude", lambda q, n: {"success": False, "error": "HTTP 429 rate limited"})
    monkeypatch.setattr(ws, "_search_brave", lambda q, n, t: {"success": False, "error": "blocked"})
    monkeypatch.setattr(ws, "_search_duckduckgo", lambda q, n, t: {"success": False, "error": "blocked"})
    r = ws.search("houdini2", 5)
    assert not r["success"] and "Claude: HTTP 429" in r["error"] and "Brave" in r["error"]


def test_tool_output_includes_summary(monkeypatch):
    from houdini_agent.utils.ai_client import AIClient
    c = AIClient.__new__(AIClient)
    ws = _fresh()
    monkeypatch.setattr(ws, "_search_claude", lambda q, n: WebSearcher._parse_claude_search(SAMPLE, n))
    c._web_searcher = ws
    out = c._execute_web_search({"query": "houdini 21 release"})
    assert out["success"] and "摘要" in out["result"] and "Houdini 21.0 was released" in out["result"]
    assert "https://www.sidefx.com/b" in out["result"]
