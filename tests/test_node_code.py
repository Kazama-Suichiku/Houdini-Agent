# -*- coding: utf-8 -*-
"""read_node_code / edit_node_code：不强制先读、精确匹配、找不到时给出原文，以及 execute_python 的报错定位。"""

import hashlib
import json
import re


from houdini_agent.core.app_tools import node_code as nc

VEX = (
    "int pt = addpoint(0, o);\n"
    "    setpointattrib(0,\"bldg_id\",pt,bid); setpointattrib(0,\"name\",pt,name);\n"
    "\tf@w = 1;\n"
)


class FakeHou:
    """模拟 app_houdini_python：从 args_prelude 取出参数，按模板类型读 / 写一个代码参数。"""

    def __init__(self, code, locked_hda=None):
        self.code = code
        self.locked_hda = locked_hda
        self.calls = []
        self.unlocked = None

    def app_houdini_python(self, code, timeout=None, undo_label=""):
        m = re.search(r"_A = _json\.loads\((.*)\)\n", code)
        a = json.loads(json.loads(m.group(1)))
        self.calls.append((a, undo_label))
        parm = a["node_path"] + "/snippet"
        if "new_code" not in a:
            return {"success": True, "value": {"parm": parm, "code": self.code, "lang": "vex",
                                               "locked_hda": self.locked_hda}}
        if hashlib.sha1(self.code.encode()).hexdigest() != a["expect"]:
            return {"success": True, "value": {"stale": True}}
        if self.locked_hda and not a["allow_hda_edit"]:
            return {"success": False, "error": "RuntimeError: HDA_LOCKED:" + self.locked_hda}
        if self.locked_hda:
            self.unlocked = self.locked_hda
        self.code = a["new_code"]
        return {"success": True, "value": {"parm": parm, "errors": [],
                                           "unlocked": self.locked_hda if a["allow_hda_edit"] else None}}


def test_read_is_verbatim_with_line_numbers():
    h = FakeHou(VEX)
    r = nc.handle(h, "read_node_code", {"node_path": "/obj/geo1/w"})
    assert r["success"]
    assert "     2\t    setpointattrib(0,\"bldg_id\",pt,bid);" in r["result"]
    assert "     3\t\tf@w = 1;" in r["result"]


def test_edit_works_without_reading_first():
    h = FakeHou(VEX)
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 1;", "new_string": "f@w = 2;"})
    assert r["success"], r
    assert h.code == VEX.replace("f@w = 1;", "f@w = 2;")


def test_edit_replaces_and_is_one_undo_group():
    h = FakeHou(VEX)
    nc.handle(h, "read_node_code", {"node_path": "/obj/geo1/w"})
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 1;", "new_string": "f@w = 2;"})
    assert r["success"], r
    assert h.code == VEX.replace("f@w = 1;", "f@w = 2;")
    assert h.calls[-1][1] == "Houdini Agent: edit_node_code"
    assert "第 3 行" in r["result"]
    # 连续再改不用重新读（读状态已更新为改后的内容）
    r2 = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 2;", "new_string": "f@w = 3;"})
    assert r2["success"]


def test_edit_applies_to_current_code_and_mismatch_points_to_read():
    h = FakeHou(VEX)
    h.code = VEX + "// user edit\n"                 # 别人改过：在当前原文上替换，不覆盖别人的改动
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 1;", "new_string": "f@w = 2;"})
    assert r["success"] and h.code.endswith("// user edit\n") and "f@w = 2;" in h.code
    before = h.code
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 9;", "new_string": "x"})
    assert not r["success"] and "没有改" in r["error"] and "read_node_code" in r["error"]
    assert h.code == before


def test_whitespace_mismatch_shows_original_lines():
    """事故复现：模型凭印象写的 old 少了缩进 / 多了空格——要把原文那几行连同空白标记给出来。"""
    h = FakeHou(VEX)
    nc.handle(h, "read_node_code", {"node_path": "/obj/geo1/w"})
    old = 'setpointattrib(0, "bldg_id", pt, bid); setpointattrib(0, "name", pt, name);'
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": old, "new_string": "x"})
    assert not r["success"]
    assert "找不到" in r["error"]
    assert "2\t" in r["error"] and "bldg_id" in r["error"]


def test_indent_only_mismatch_is_named():
    h = FakeHou(VEX)
    nc.handle(h, "read_node_code", {"node_path": "/obj/geo1/w"})
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": "f@w = 1;\n", "new_string": "x\n"})
    assert r["success"]          # 子串本身能找到，直接替换
    old = '\tsetpointattrib(0,"bldg_id",pt,bid); setpointattrib(0,"name",pt,name);'   # 原文是 4 空格缩进
    r = nc.handle(h, "edit_node_code", {"node_path": "/obj/geo1/w", "old_string": old, "new_string": "y"})
    assert not r["success"] and "只有空白不一致" in r["error"] and "····setpointattrib" in r["error"]


def test_multiple_matches_need_context():
    code = "a = 1;\nb = 2;\na = 1;\n"
    out, msg, _ = nc.apply_edit(code, "a = 1;", "a = 3;", False)
    assert out is None and "2 次" in msg and "1、3" in msg
    out, msg, line = nc.apply_edit(code, "a = 1;", "a = 3;", True)
    assert out == "a = 3;\nb = 2;\na = 3;\n" and line == 1


def test_locked_hda_needs_explicit_permission():
    h = FakeHou(VEX, locked_hda="/obj/forest/buildings")
    r = nc.handle(h, "read_node_code", {"node_path": "/obj/forest/buildings/w"})
    assert "allow_hda_edit" in r["result"]
    kw = {"node_path": "/obj/forest/buildings/w", "old_string": "f@w = 1;", "new_string": "f@w = 2;"}
    r = nc.handle(h, "edit_node_code", kw)
    assert not r["success"] and "/obj/forest/buildings" in r["error"] and h.code == VEX
    r = nc.handle(h, "edit_node_code", dict(kw, allow_hda_edit=True))
    assert r["success"] and h.unlocked == "/obj/forest/buildings" and "已解锁" in r["result"]


def test_tools_registered():
    from houdini_agent.core import app_tools
    from houdini_agent.core.app_tools.checkpoints import MUTATING_TOOLS
    names = {t["function"]["name"] for t in app_tools.all_schemas()}
    assert "edit_node_code" in app_tools.confirm_names()
    assert "edit_node_code" in MUTATING_TOOLS
    assert {"read_node_code", "edit_node_code"} <= names
    assert "read_node_code" in app_tools.readonly_names()


# ---------------- execute_python 的报错 ----------------

def _run_and_format(code):
    from houdini_agent.utils.mcp.tools import exec_ops
    import linecache
    linecache.cache[exec_ops._EXEC_FILENAME] = (len(code), None, code.splitlines(True), exec_ops._EXEC_FILENAME)
    try:
        exec(compile(code, exec_ops._EXEC_FILENAME, "exec"), {})
    except Exception as e:
        return exec_ops._format_exec_error(e, code)
    raise AssertionError("code did not raise")


def test_bare_assert_names_the_failing_line():
    msg = _run_and_format("s = 'abc'\nold = 'x'\nassert s.count(old)==1\n")
    assert msg.startswith("AssertionError")
    assert "第 3 行的断言不成立: assert s.count(old)==1" in msg
    assert "exec_ops.py" not in msg          # 不暴露执行器自身的调用栈


def test_error_location_inside_function():
    msg = _run_and_format("def f(n):\n    return n.parm('x').eval()\n\nf(None)\n")
    assert "AttributeError" in msg and "出错位置: 第 2 行: return n.parm('x').eval()" in msg


def test_usage_hint_not_appended_to_runtime_errors():
    from houdini_agent.utils.mcp.client import HoudiniMCP
    m = HoudiniMCP.__new__(HoudiniMCP)
    assert m._append_usage_hint("execute_python", "AssertionError") == "AssertionError"
    assert "正确调用方式" in m._append_usage_hint("set_node_parameter", "bad")
