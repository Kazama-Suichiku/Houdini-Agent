# -*- coding: utf-8 -*-
"""节点文档：第 1 页也走缓存；本地帮助服务器连不上后冷却，不再每次白等超时。"""
from houdini_agent.utils.mcp.tools import doc_ops as d


class _Fake:
    def nodeTypeCategories(self):
        return {}


class _M(d.DocOpsMixin):
    pass


def test_page1_cached_and_help_server_cooldown(monkeypatch):
    monkeypatch.setattr(d, "hou", _Fake())
    monkeypatch.setattr(d.DocOpsMixin, "_doc_page_cache", {})
    monkeypatch.setattr(d.DocOpsMixin, "_help_down_until", 0.0)
    calls = []

    class _Exc:
        ConnectionError = ConnectionError
        Timeout = TimeoutError

    class _Resp:
        status_code = 200
        text = "<p>" + "scatter docs " * 20 + "</p>"

    def get(url, timeout):
        calls.append(url)
        if url.startswith("http://127.0.0.1"):
            raise ConnectionError("down")
        return _Resp()

    monkeypatch.setattr(d, "requests", type("R", (), {"get": staticmethod(get), "exceptions": _Exc}))
    monkeypatch.setattr(d, "read_settings", lambda: object())
    m = _M()
    ok, _ = m._get_houdini_local_doc("scatter")
    assert ok and len(calls) == 2                      # 本地失败 → 在线
    ok, _ = m._get_houdini_local_doc("scatter")
    assert ok and len(calls) == 2                      # 第 1 页命中缓存
    ok, _ = m._get_houdini_local_doc("copytopoints")
    assert ok and len(calls) == 3                      # 本地服务器冷却中，直接在线
