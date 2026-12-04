# -*- coding: utf-8 -*-
"""会话目录跟着 get_cache_dir 走（测试不能写进真实的 cache/qml_sessions，会覆盖用户的会话列表）；英文界面的斜杠命令表没有中文。"""
from pathlib import Path


def test_session_cache_dir_follows_repo_cache(isolated_paths):
    from houdini_agent.ui.controller import Controller
    assert Controller._session_cache_dir() == Path(isolated_paths) / "cache" / "qml_sessions"


def test_slash_table_english_has_no_chinese():
    import re
    from houdini_agent.ui.mixins.slash_mixin import ControllerSlashMixin, _COMMANDS
    m = ControllerSlashMixin()
    m._lang = "en"
    builtin = [c for c in m._slash_table() if c["kind"] == "builtin"]
    assert len(builtin) == len(_COMMANDS)
    assert not [c for c in builtin if re.search(r"[一-鿿]", c["args"] + c["desc"])]
