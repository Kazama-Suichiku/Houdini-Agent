# -*- coding: utf-8 -*-
"""核对 Skill 里写到的节点类型 / 参数名 / HOM API / VEX 函数是否真实存在。

数据来源：
  - tools/houdini_names.json：hython 导出的全部节点类型与参数名（含 Labs 等已装包），
    用 `hython tools/dump_houdini_names.py` 重新生成
  - Doc/vex.zip、Doc/hom.zip（或 $HFS/houdini/help）：VEX 函数与 HOM 名

用法：python tools/check_skill_names.py
  「错误」：带命名空间的节点名、createNode / node_type 参数、hou.* 调用、VEX 代码里的函数调用——不存在就是写错
  「可疑」：反引号里的小写标识符，既不是节点、参数、VEX、HOM、工具名，也不在 ALLOW 白名单里
tests/test_skill_names.py 要求两者都为空。
"""

from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "houdini_agent" / "plugins"
SKILL_DIRS = (SKILLS / "core" / "skills", SKILLS / "houdini" / "skills")
NAMES_JSON = Path(__file__).resolve().parent / "houdini_names.json"
sys.path.insert(0, str(ROOT))

# 反引号里出现、但本来就不是节点 / 参数名的合法词：几何属性、高度场图层、
# 外部 API 字段、Python / 命令行词等。新增时说明类别，别把写错的节点名塞进来。
ALLOW = {
    # 粒子 / 几何属性
    "age", "born", "dead", "hitnum", "hitpos", "impulse", "respawn", "piece_attrib", "prim_attrib",
    "sourceprim", "sourceprimnum", "sourceprimuv", "variant", "instancefile", "unique", "intersection",
    "capturecrumbs",
    # KineFX 关节属性
    "localtransform", "rest_transform",
    # 毛发 / 肌肉组织属性与组名
    "skinprim", "skinprimuv", "templatenames", "muscle_id", "surface_triangles", "tissue_core",
    "tissue_inner_surface", "tissue_outer_surface", "tissue_shell", "curveu",
    # 高度场图层
    "bedrock", "debris", "flowdir", "foam", "hardness", "sediment", "water", "cliffs", "mesa",
    # 菜单值 / 名称前缀
    "maxaxis", "ml_cv",
    # Meshy API 字段
    "preview_task_id", "texture_image_url", "texture_prompt", "texture_resolution",
    # Python / 运行时
    "cwd", "subprocess", "tool_name", "compile", "def", "self", "pxr",
    # HOM 方法的关键字参数（已按真实签名核对）
    "hda_file_name", "install_path", "min_num_inputs", "max_num_inputs", "template_node", "asset_definition",
    "icon_names", "item_generator_script", "menu_items", "menu_labels",
    # 文档里作为「不存在」反例出现的词
    "author", "copyright_text", "save_as_embedding",
    # 菜单 token 值 / 由命名方案生成的参数名 / 文件格式 / intrinsic
    "opaque", "auto", "uvtangent", "world", "vectordisp", "freq1", "freq2", "abc", "measuredarea",
    "mean", "rms", "sumsquare", "curved", "straight", "elements", "pointnormal", "houdini", "osdcc", "osdloop",
    "osdbilinear", "sdfunion", "piece",
}


def help_dir() -> Path:
    hfs = os.environ.get("HFS")
    for c in ((Path(hfs) / "houdini" / "help") if hfs else None, ROOT / "Doc"):
        if c and (c / "vex.zip").exists():
            return c
    raise SystemExit("找不到 vex.zip / hom.zip")


class Names:
    def __init__(self, hd: Path = None):
        hd = hd or help_dir()
        data = json.loads(NAMES_JSON.read_text(encoding="utf-8"))
        self.houdini = data.get("houdini", "")
        self.nodes: Set[str] = set()       # kinefx::skeleton、apex::autorigcomponent::2.0、scatter
        self.bare: Set[str] = set()        # 去掉命名空间与版本号的短名
        for full in data["nodes"]:
            t = full.split("/", 1)[1]
            self.nodes.add(t)
            self.nodes.add(self._no_ver(t))
            self.bare.add(self._no_ver(t).split("::")[-1])
        self.parms: Set[str] = set(data["parms"])
        self.hou_top: Set[str] = set(data.get("hou", []))      # dir(hou)：hou.parm 这类与类同名的函数帮助里查不到
        with zipfile.ZipFile(hd / "vex.zip") as z:
            self.vex = {Path(n).stem for n in z.namelist() if n.endswith(".txt")}
        from houdini_agent.utils.doc_rag import HoudiniDocIndex
        self.hom = set(HoudiniDocIndex(str(hd)).hom_index)
        self.hom_last = {h.rsplit(".", 1)[-1] for h in self.hom}
        self.tools = self._tool_names()

    @staticmethod
    def _no_ver(t: str) -> str:
        return re.sub(r"::\d+(\.\d+)*$", "", t)

    @staticmethod
    def _tool_names() -> Set[str]:
        """工具名 + 工具参数名（skill 里常单独写参数名，如 `model_path`）。"""
        schemas = []
        try:
            from houdini_agent.core import app_tools
            schemas += app_tools.all_schemas(include_deferred=True)
        except Exception:
            pass
        try:
            from houdini_agent.utils.ai_client import HOUDINI_TOOLS
            schemas += HOUDINI_TOOLS
        except Exception:
            pass
        try:
            from houdini_agent.meshy import MESHY_TOOLS
            schemas += MESHY_TOOLS
        except Exception:
            pass
        out = set()
        for t in schemas:
            fn = t.get("function") or {}
            out.add(fn.get("name", ""))
            out |= set(((fn.get("parameters") or {}).get("properties") or {}).keys())
        return out

    def node_ok(self, t: str) -> bool:
        return t in self.nodes or self._no_ver(t) in self.nodes

    def hom_ok(self, name: str) -> bool:
        parts = name.split(".")
        if name in self.hom or (len(parts) == 2 and parts[1] in self.hou_top):
            return True
        for k in (3, 2):
            if len(parts) >= k and ".".join(parts[:k]) in self.hom:
                # hou.Class.method / hou.module.func / hou.enum.Value（枚举值不单独收录）
                return k == 3 or len(parts) <= 3
        return False


_CREATE = re.compile(r"""(?:createNode|createOutputNode|createInputNode)\(\s*["']([\w:.\-]+)["']"""
                     r"""|node_type\s*[=:]\s*["']([\w:.\-]+)["']""")
_HOM = re.compile(r"\bhou\.[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
_NS_TOKEN = re.compile(r"`([a-z][\w]*::[\w:.\-]+)`")
_TOKEN = re.compile(r"`([a-z][a-z0-9_]{2,})`")
_FENCE = re.compile(r"```(\w*)\n(.*?)```", re.S)
_VEX_CALL = re.compile(r"\b([a-z_][a-z0-9_]*)\s*\(")
_VEX_KEYWORDS = {"if", "for", "foreach", "while", "return", "int", "float", "vector", "vector2", "vector4",
                 "matrix", "matrix3", "matrix2", "string", "dict", "function", "void", "else", "do", "break",
                 "continue", "export", "const", "struct", "bsdf", "typedef"}


def check_text(text: str, names: Names) -> Tuple[List[str], List[str]]:
    errors, suspects = set(), set()
    for m in _CREATE.finditer(text):
        t = m.group(1) or m.group(2)
        if t and "/" not in t and not names.node_ok(t):
            errors.add("节点类型不存在: %s" % t)
    for m in _NS_TOKEN.finditer(text):
        t = m.group(1).rstrip(".")
        if not names.node_ok(t) and t.split("::")[0] != "hou":
            errors.add("节点类型不存在: %s" % t)
    for m in _HOM.finditer(text):
        n = m.group(0).rstrip(".")
        if n != "hou" and not names.hom_ok(n):
            errors.add("HOM 不存在: %s" % n)
    for lang, body in _FENCE.findall(text):
        if lang.lower() == "vex":
            defined = set(re.findall(r"\b(?:int|float|vector|vector2|vector4|matrix|matrix3|string|void|function)\s+([a-z_]\w*)\s*\(", body))
            for f in _VEX_CALL.findall(body):
                if f not in names.vex and f not in _VEX_KEYWORDS and f not in defined:
                    errors.add("VEX 函数不存在: %s" % f)
    for t in _TOKEN.findall(text):
        if (t in names.nodes or t in names.bare or t in names.parms or t in names.vex or t in names.hom_last
                or t in names.tools or t in ALLOW):
            continue
        suspects.add(t)
    return sorted(errors), sorted(suspects)


def scan(names: Names = None) -> Dict[str, Tuple[List[str], List[str]]]:
    names = names or Names()
    out = {}
    for md in sorted(f for d in SKILL_DIRS for f in d.rglob("*.md")):
        e, s = check_text(md.read_text(encoding="utf-8", errors="replace"), names)
        if e or s:
            out[str(md.relative_to(SKILLS)).replace("\\", "/")] = (e, s)
    return out


if __name__ == "__main__":
    res = scan()
    ne = sum(len(v[0]) for v in res.values())
    ns = sum(len(v[1]) for v in res.values())
    for k, (e, s) in res.items():
        print("\n## %s" % k)
        for x in e:
            print("  错误:", x)
        if s:
            print("  可疑:", ", ".join(s))
    print("\n错误 %d 处，可疑 %d 处，涉及 %d 个文件" % (ne, ns, len(res)))
