# -*- coding: utf-8 -*-
"""在 hython 里跑的真实 Houdini 检查（test_houdini_tools.py 在设了 HOUDINI_AGENT_HYTHON 时调用）。
只用内存里的新场景，不碰任何 .hip。参数：仓库根目录、数据目录。"""
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import hou

from houdini_agent.utils import app_dirs
app_dirs.data_root = lambda: Path(sys.argv[2])
from houdini_agent.bridge import server
from houdini_agent.utils.mcp import HoudiniMCP

mcp = HoudiniMCP()


def call(tool, **kw):
    return mcp.execute_tool(tool, kw)


def undo(op, res):
    return server._undo_node_op({"op": op, "snapshot": res.get("_undo_snapshot")})


def names(node):
    return [n and n.name() for n in node.inputs()]


def keys(parm, pairs):
    for frame, value in pairs:
        k = hou.Keyframe()
        k.setFrame(frame)
        k.setValue(value)
        k.setExpression("bezier()")
        parm.setKeyframe(k)


def test_undo_parameters():
    geo = hou.node("/obj").createNode("geo", "params")
    f, x, y = geo.createNode("file", "F"), geo.createNode("xform", "X"), geo.createNode("xform", "Y")
    f.parm("file").set("$HIP/geo/$F4.bgeo")
    r = call("set_node_parameter", node_path=f.path(), param_name="file", value="D:/other.bgeo")
    assert "$HIP/geo/$F4.bgeo" in r["result"]
    assert undo("modify", r)["success"] and f.parm("file").unexpandedString() == "$HIP/geo/$F4.bgeo"

    g = geo.createNode("file", "G")
    g.parm("file").set("$HIP/g.bgeo")
    r = call("set_node_parameter", node_path=g.path(), param_name="file", value='`chs("../F/file")`')
    assert undo("modify", r)["success"]
    assert g.parm("file").unexpandedString() == "$HIP/g.bgeo" and f.parm("file").unexpandedString() == "$HIP/geo/$F4.bgeo"

    keys(x.parm("tx"), [(1, 0), (10, 5)])
    x.parm("ty").setExpression("hou.frame()", hou.exprLanguage.Python)
    x.parm("tz").setExpression('ch("../Y/tz")')          # set() 会写到 Y/tz
    y.parm("tz").set(3)
    r = call("set_node_parameter", node_path=x.path(), param_name="t", value=[9, 9, 9])
    assert y.parm("tz").eval() == 9
    assert undo("modify", r)["success"]
    assert [k.value() for k in x.parm("tx").keyframes()] == [0, 5]
    assert x.parm("ty").expression() == "hou.frame()" and x.parm("ty").expressionLanguage() == hou.exprLanguage.Python
    assert x.parm("tz").expression() == 'ch("../Y/tz")' and y.parm("tz").eval() == 3

    r = call("set_node_parameter", node_path=y.path(), param_name="tx", value=0)
    assert r["success"] and "_undo_snapshot" not in r
    r = call("set_node_parameter", node_path=y.path(), param_name="tx", value=4)
    y.destroy()
    u = undo("modify", r)
    assert not u["success"] and "已不存在" in u["error"]


def test_undo_delete():
    geo = hou.node("/obj").createNode("geo", "nodes")
    a, b, c = geo.createNode("box", "A"), geo.createNode("xform", "B"), geo.createNode("grid", "C")
    b.setInput(0, a)
    merge, cp, sub = geo.createNode("merge", "M"), geo.createNode("copytopoints::2.0", "CP"), geo.createNode("subnet", "S")
    for i, n in enumerate((a, b, c)):
        merge.setInput(i, n)
    cp.setInput(0, a)
    cp.setInput(1, b)
    dot = geo.createNetworkDot()
    dot.setInput(0, b)
    last = geo.createNode("xform", "X")
    last.setInput(0, dot)
    b.parm("ty").setExpression("$F")
    keys(b.parm("tx"), [(1, 0), (10, 5)])
    b.addSpareParmTuple(hou.StringParmTemplate("note", "note", 1))
    b.parm("note").set("$HIP/$F4")
    b.setPosition((3, -4))
    c.setDisplayFlag(True)

    r = call("delete_node", node_path=b.path())
    assert names(merge) == ["A", "A", "C"]                # Houdini 删除时把下游改接到上游
    u = undo("delete", r)
    assert u == {"success": True, "result": "restored: /obj/nodes/B"}, u
    b = geo.node("B")
    assert names(b) == ["A"] and names(merge) == ["A", "B", "C"] and names(cp) == ["A", "B"]
    assert dot.inputItem() == b and names(last) == ["B"]
    assert b.parm("ty").expression() == "$F" and len(b.parm("tx").keyframes()) == 2
    assert b.parm("note").unexpandedString() == "$HIP/$F4" and tuple(b.position()) == (3, -4)
    assert c.isDisplayFlagSet() and not b.isDisplayFlagSet()
    again = undo("delete", r)
    assert not again["success"] and "已经存在" in again["error"]

    r = call("delete_node", node_path=a.path())           # 没有上游：下游的输入被断开
    assert undo("delete", r)["success"]
    assert names(merge) == ["A", "B", "C"] and names(cp) == ["A", "B"] and names(geo.node("B")) == ["A"]

    sub.setInput(0, a if hou.node("/obj/nodes/A") is None else geo.node("A"))
    inner, tail = sub.createNode("xform", "in1"), sub.createNode("xform", "in2")
    inner.setInput(0, sub.indirectInputs()[0])
    tail.setInput(0, inner)
    r = call("delete_node", node_path=inner.path())
    assert undo("delete", r)["success"]
    assert sub.node("in1").inputConnections()[0].inputItem() == sub.indirectInputs()[0] and names(tail) == ["in1"]
    r = call("delete_node", node_path=sub.path())         # 整个子网：内部连线和内容都回来
    assert undo("delete", r)["success"]
    assert names(geo.node("S")) == ["A"] and names(geo.node("S/in2")) == ["in1"]

    r = call("delete_node", node_path="/obj/nodes/B")
    merge.setInput(1, c)                                  # 用户之后又改了连线：不动它，并说明
    u = undo("delete", r)
    assert not u["success"] and "/obj/nodes/M" in u["error"] and "/obj/nodes/B" in u["error"]
    assert merge.inputs()[1] == c and names(cp) == ["A", "B"]


def test_verify_whole_scene():
    obj = hou.node("/obj")
    obj.createNode("geo", "clean").createNode("box")
    bad = obj.createNode("geo", "broken").createNode("attribwrangle", "bad")
    bad.setInput(0, bad.parent().createNode("box"))
    bad.parm("snippet").set("int a = ;")
    assert "验证通过" in call("verify_and_summarize", check_items=[], expected_result="")["result"]   # 没 cook 过的不强制 cook
    try:
        bad.cook(True)
    except hou.OperationFailed:
        pass
    r = call("verify_and_summarize", check_items=[], expected_result="")["result"]
    assert "验证未通过" in r and "/obj/broken/bad" in r, r
    bad.destroy()
    mat = hou.node("/mat").createNode("principledshader::2.0")
    hou.node("/out").createNode("geometry", "rop").parm("soppath").set("/obj/none")
    assert mat and "检查范围" in call("verify_and_summarize", check_items=[], expected_result="")["result"]


def test_import_names():
    import os
    src = os.path.join(sys.argv[2], "椅子.obj")
    with open(src, "w") as f:
        f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    seen = []
    for name in (None, "3号 椅子", "9", "--", "chair-a"):
        r = call("import_3d_asset", model_path=src, build_material=True, **({"name": name} if name else {}))
        assert r["success"], r
        seen.append(r["result"])
    assert "/obj/meshy_asset_" in seen[0] and len(set(seen)) == 5 and hou.node("/obj/chair_a") is not None


def test_import_quad_fbx_keeps_quads_and_uses_our_material():
    """Meshy T3 四边面 FBX：File SOP 读进来仍是四边面；FBX 自带的面级材质路径要删掉，否则盖住贴图材质。"""
    import os
    src = hou.node("/obj").createNode("geo", "fbx_src")
    mat = src.createNode("material")
    mat.setInput(0, src.createNode("box"))
    mat.parm("shop_materialpath1").set(hou.node("/mat").createNode("principledshader::2.0", "fbx_srcmat").path())
    mat.setDisplayFlag(True)
    fbx = os.path.join(sys.argv[2], "quad.fbx")
    rop = hou.node("/out").createNode("filmboxfbx")
    rop.parm("startnode").set(src.path())
    rop.parm("sopoutput").set(fbx)
    rop.render()
    r = call("import_3d_asset", model_path=fbx, build_material=True)
    assert r["success"], r
    geo = hou.node(r["result"].split("已导入: ")[1].splitlines()[0])
    g = geo.displayNode().geometry()
    assert {len(p.vertices()) for p in g.prims()} == {4}
    assert g.findPrimAttrib("shop_materialpath") is None
    assert geo.parm("shop_materialpath").eval().startswith("/mat/")


def test_find_by_value():
    geo = hou.node("/obj").createNode("geo", "find")
    n = geo.createNode("xform", "two")
    n.parm("tx").set(2)
    geo.createNode("file", "f").parm("file").set("$HIP/a.bgeo")
    for v in (2, 2.0, "2", "2.0"):
        assert "/obj/find/two" in call("find_nodes_by_param", param_name="tx", value=v, network_path=geo.path())["result"]
    assert not call("find_nodes_by_param", param_name="tx", value=2.5, network_path=geo.path())["success"]
    assert call("find_nodes_by_param", param_name="file", value="$HIP/a.bgeo", network_path=geo.path())["success"]
    assert call("find_nodes_by_param", param_name="file", value="*.bgeo", network_path=geo.path())["success"]
    assert call("find_nodes_by_param", param_name="xOrd", value="srt", network_path=geo.path())["success"]


def test_search_category():
    r = call("search_node_types", keyword="switch", category="sop", limit=50)["result"]
    assert "`sop/switch`" in r and all(ln.startswith("- `sop/") for ln in r.splitlines() if ln.startswith("- "))
    assert "`cop2/" in call("search_node_types", keyword="switch", category="cop", limit=50)["result"]


def test_node_parameters_listing():
    geo = hou.node("/obj").createNode("geo", "listing")
    w, x, m = geo.createNode("attribwrangle", "w"), geo.createNode("xform", "x"), geo.createNode("mountain::2.0", "m")
    w.parm("snippet").set("@P.y = 1;\n@Cd = 1;")
    x.parm("tx").setExpression("$F*2")
    text = call("get_node_parameters", node_path=w.path())["result"]
    line = next(ln for ln in text.splitlines() if ln.startswith("- snippet "))
    assert "read_node_code" in line and " *" in line and "- group (" in text and "(Folder, Code)" not in text, text
    lines = {ln.split(" ")[1]: ln for ln in call("get_node_parameters", node_path=x.path())["result"].splitlines()
             if ln.startswith("- ")}
    assert "current=(2.0, 0.0, 0.0) *" in lines["t"] and "tx=$F*2" in lines["t"], lines["t"]
    assert "current=(1.0, 1.0, 1.0)" in lines["s"] and " *" not in lines["s"]
    assert len(call("get_node_parameters", node_path=m.path())["result"].splitlines()) > 25


def test_edit_crlf_code():
    from houdini_agent.core.app_tools import node_code
    w = hou.node("/obj").createNode("geo", "crlf").createNode("attribwrangle", "w")
    w.parm("snippet").set("@P.y = 1;\r\n@Cd = 1;\r\n")

    class Ctx:
        def app_houdini_python(self, code, timeout=None, undo_label=""):
            g = {"hou": hou}
            exec(code, g)
            return {"success": True, "value": g.get("_result"), "stdout": "", "error": ""}
    r = node_code.edit_node_code(Ctx(), {"node_path": w.path(), "old_string": "@Cd = 1;", "new_string": "@Cd = 2;"})
    assert r["success"] and w.parm("snippet").eval() == "@P.y = 1;\n@Cd = 2;\n", r


def test_explicit_parent():
    geo = hou.node("/obj").createNode("geo", "batch")
    r = call("create_nodes_batch", parent_path=geo.path(), nodes=[{"id": "a", "type": "box"}, {"id": "b", "type": "xform"}],
             connections=[{"from": "a", "to": "b", "input": 0}])
    assert r["success"] and len(geo.children()) == 2, r
    assert "/obj/nope" in call("create_nodes_batch", parent_path="/obj/nope", nodes=[{"id": "a", "type": "box"}])["error"]
    assert "/obj/nope" in call("layout_nodes", network_path="/obj/nope")["error"]


failed = 0
for fn in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    if len(sys.argv) > 3 and sys.argv[3] not in fn.__name__:
        continue
    try:
        fn()
        print("PASS", fn.__name__)
    except Exception:
        import traceback
        traceback.print_exc()
        print("FAIL", fn.__name__)
        failed = 1
sys.exit(failed)
