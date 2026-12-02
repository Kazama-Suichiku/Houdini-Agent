# -*- coding: utf-8 -*-
"""用 hython 导出当前 Houdini（含已装的 Labs 等包）全部节点类型名与参数名，供 Skill 名字核对使用。

    hython tools/dump_houdini_names.py  [输出路径，默认 tools/houdini_names.json]

输出：{"houdini": 版本, "nodes": ["sop/kinefx::skeleton", ...], "parms": [所有节点参数名的并集], "hou": dir(hou)}
"""
import json
import sys
import time
from pathlib import Path

import hou

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "houdini_names.json"
t0 = time.time()
nodes, parms = [], set()
for cat_name, cat in hou.nodeTypeCategories().items():
    for name, nt in cat.nodeTypes().items():
        nodes.append("%s/%s" % (cat_name.lower(), name))
        try:
            stack = list(nt.parmTemplates())
        except Exception:
            stack = []
        while stack:
            p = stack.pop()
            parms.add(p.name())
            if isinstance(p, hou.FolderParmTemplate):
                stack.extend(p.parmTemplates())
data = {"houdini": hou.applicationVersionString(), "nodes": sorted(nodes), "parms": sorted(parms),
        "hou": sorted(n for n in dir(hou) if not n.startswith("_"))}
out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("node types: %d, parm names: %d -> %s (%.0fs)" % (len(nodes), len(parms), out, time.time() - t0))
