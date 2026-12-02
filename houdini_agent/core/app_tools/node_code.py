# -*- coding: utf-8 -*-
"""节点代码的读与改（对齐 Claude Code 的 Read / Edit）。

- read_node_code : 原样读出 Wrangle 的 VEX、Python SOP 等代码参数，带行号，不去空白、不截断。
- edit_node_code : 精确字符串替换。必须先 read_node_code 且读后代码未被改动；
                   old_string 要逐字一致且唯一（或 replace_all）。匹配不上时返回最接近的原文行，
                   标出空白差异，模型照抄即可，不用凭记忆重拼。

代码在 Houdini 主线程经 ctx.app_houdini_python 读写，模型给的字符串一律经 args_prelude 注入。
写回时校验读到的内容哈希，读后代码被别人改过就拒绝，避免覆盖。整个修改是一个撤销组。
"""

from __future__ import annotations

import difflib
import hashlib
import re
import threading
from typing import Dict, List, Optional, Tuple

from .checkpoints import args_prelude

# 依次尝试的代码参数名（Wrangle / Python SOP / Python 脚本类节点 / VOP 内联代码）
CODE_PARMS = ("snippet", "python", "code", "script", "vexsrc", "pythoncode")

# 读状态：参数路径 → 读到的代码哈希（edit 前必须读过，且读后未被改动）
_READ: Dict[str, str] = {}
_LOCK = threading.Lock()


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


TOOLS = [
    {"type": "function", "function": {
        "name": "read_node_code",
        "description": "原样读取节点里的代码（Wrangle 的 VEX、Python SOP 的 Python 等），带行号、保留全部空白。"
                       "修改代码前必须先用它读；要改局部用 edit_node_code，不要用 execute_python 自己做字符串替换。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "节点路径，如 /obj/geo1/attribwrangle1"},
            "parm_name": {"type": "string", "description": "代码参数名；省略时自动识别（snippet / python / code …）"},
            "offset": {"type": "integer", "description": "从第几行开始（1 起），代码很长时分段读"},
            "limit": {"type": "integer", "description": "最多读多少行，默认 400"},
        }, "required": ["node_path"]}}},
    {"type": "function", "function": {
        "name": "edit_node_code",
        "description": "精确替换节点代码里的一段文本：把 old_string 换成 new_string。必须先 read_node_code 读过；"
                       "old_string 要与原文逐字一致（含缩进与空格，不带行号前缀）且唯一，否则带更多上下文或用 replace_all=true。"
                       "节点在锁定的 HDA 内部时需要 allow_hda_edit=true（会解锁该 HDA 实例）。可用 Ctrl+Z 一次撤销。",
        "parameters": {"type": "object", "properties": {
            "node_path": {"type": "string", "description": "节点路径"},
            "old_string": {"type": "string", "description": "要替换的原文"},
            "new_string": {"type": "string", "description": "替换后的文本"},
            "parm_name": {"type": "string", "description": "代码参数名；省略时自动识别"},
            "replace_all": {"type": "boolean", "description": "替换全部出现处，默认 false"},
            "allow_hda_edit": {"type": "boolean", "description": "节点在锁定 HDA 内时，先解锁该 HDA 实例再改，默认 false"},
        }, "required": ["node_path", "old_string", "new_string"]}}},
]
READONLY = {"read_node_code"}
CONFIRM = {"edit_node_code"}
DEFERRED: set = set()


# ─────────────────────────── Houdini 侧模板 ───────────────────────────

_FIND_PARM = r'''
_n = hou.node(_A["node_path"])
if _n is None:
    raise RuntimeError("节点不存在: " + _A["node_path"])
_p = None
if _A.get("parm_name"):
    _p = _n.parm(_A["parm_name"])
    if _p is None:
        raise RuntimeError("参数不存在: %s/%s" % (_n.path(), _A["parm_name"]))
else:
    for _nm in _A["candidates"]:
        _q = _n.parm(_nm)
        if _q is not None and _q.parmTemplate().type() == hou.parmTemplateType.String:
            _p = _q
            break
    if _p is None:
        raise RuntimeError("%s 没有可识别的代码参数（试过 %s）；请用 parm_name 指定" % (
            _n.path(), ", ".join(_A["candidates"])))
try:
    _code = _p.unexpandedString()
except Exception:
    _code = _p.eval()
# 锁住它的最外层 HDA 实例（嵌套时必须从最外层解锁）
_hda = None
try:
    if _n.isInsideLockedHDA():
        _a = _n.parent()
        while _a is not None:
            if _a.isLockedHDA():
                _hda = _a.path()
            _a = _a.parent()
except Exception:
    _hda = None
'''

_READ_CODE = _FIND_PARM + r'''
_lang = "python" if _p.name() in ("python", "pythoncode") or "python" in _n.type().name().lower() else "vex"
_result = {"parm": _p.path(), "code": _code, "lang": _lang, "locked_hda": _hda}
'''

_WRITE_CODE = _FIND_PARM + r'''
import hashlib as _hl
if _hl.sha1(_code.encode("utf-8")).hexdigest() != _A["expect"]:
    _result = {"stale": True}
else:
    if _hda and _A["allow_hda_edit"]:
        _o = hou.node(_hda)
        if _o is not None and hasattr(_o, "allowEditingOfContents"):
            _o.allowEditingOfContents()
    elif _hda:
        raise RuntimeError("HDA_LOCKED:" + _hda)
    _p.set(_A["new_code"])
    _errs = []
    try:
        _errs = list(_n.errors())
    except Exception:
        pass
    _result = {"parm": _p.path(), "errors": _errs[:5], "unlocked": _hda if (_hda and _A["allow_hda_edit"]) else None}
'''


# ─────────────────────────── 纯文本逻辑（可单测） ───────────────────────────

def numbered(code: str, start: int = 1, limit: Optional[int] = None) -> Tuple[str, int, int]:
    """cat -n 风格带行号文本。返回 (文本, 首行号, 末行号)。"""
    lines = code.split("\n")
    total = len(lines)
    s = max(1, start)
    e = total if limit is None else min(total, s + max(1, limit) - 1)
    out = ["%6d\t%s" % (i, lines[i - 1]) for i in range(s, e + 1)] if total else []
    return "\n".join(out), s, e


def _show_ws(s: str) -> str:
    return s.replace("\t", "→").replace(" ", "·")


def _collapse(s: str) -> str:
    """去掉全部空白：缩进、Tab、逗号后的空格差异都视为「只差空白」。"""
    return re.sub(r"\s+", "", s)


def mismatch_hint(code: str, old: str) -> str:
    """old_string 找不到时：给出原文里最接近的位置，空白差异用 · / → 标出，便于照抄。"""
    lines = code.split("\n")
    o_lines = old.split("\n")
    # 1) 只差空白：按「空白折叠后」逐窗口比对
    n = len(o_lines)
    target = _collapse(old)
    if target:
        for i in range(0, max(1, len(lines) - n + 1)):
            if _collapse("\n".join(lines[i:i + n])) == target:
                body = "\n".join("%6d\t%s" % (i + k + 1, _show_ws(lines[i + k])) for k in range(n))
                yours = "\n".join("      \t%s" % _show_ws(x) for x in o_lines)
                return ("只有空白不一致（· 是空格，→ 是 Tab）。原文第 %d 行起：\n%s\n你给的：\n%s"
                        % (i + 1, body, yours))
    # 2) 最像的若干行（按 old 的第一行非空行找）
    first = next((x for x in o_lines if x.strip()), "")
    if not first:
        return ""
    scored = sorted(((difflib.SequenceMatcher(None, first.strip(), ln.strip()).ratio(), i)
                     for i, ln in enumerate(lines) if ln.strip()), reverse=True)[:3]
    scored = [x for x in scored if x[0] >= 0.5]
    if not scored:
        return "原文里没有相近的行，代码可能已经和你记得的不一样了，请重新 read_node_code。"
    rows = "\n".join("%6d\t%s" % (i + 1, lines[i]) for _, i in sorted(scored, key=lambda x: x[1]))
    return "原文里最接近的行：\n%s" % rows


def apply_edit(code: str, old: str, new: str, replace_all: bool) -> Tuple[Optional[str], str, int]:
    """返回 (新代码 或 None, 错误/说明, 首处行号)。"""
    if old == "":
        return None, "old_string 为空——要整段重写请用 set_node_parameter", 0
    if old == new:
        return None, "old_string 与 new_string 相同，无需修改", 0
    cnt = code.count(old)
    if cnt == 0:
        hint = mismatch_hint(code, old)
        return None, "old_string 在代码里找不到。" + ("\n" + hint if hint else ""), 0
    if cnt > 1 and not replace_all:
        pos, at = [], 0
        while True:
            k = code.find(old, at)
            if k < 0:
                break
            pos.append(code[:k].count("\n") + 1)
            at = k + 1
        return None, ("old_string 出现 %d 次（第 %s 行），不唯一。请带上更多上下文使其唯一，或设置 replace_all=true。"
                      % (cnt, "、".join(str(x) for x in pos[:10]))), 0
    line_no = code[:code.find(old)].count("\n") + 1
    out = code.replace(old, new) if replace_all else code.replace(old, new, 1)
    return out, "替换 %d 处" % (cnt if replace_all else 1), line_no


# ─────────────────────────── handlers ───────────────────────────

def _hpy(ctx, code: str, timeout: float = 30.0, undo_label: str = "") -> dict:
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is None:
        return {"success": False, "error": "当前环境不支持 Houdini 执行"}
    res = fn(code, timeout=timeout, undo_label=undo_label) if undo_label else fn(code, timeout=timeout)
    return res if isinstance(res, dict) else {"success": False, "error": "Houdini 返回异常"}


def _first_err(res: dict) -> str:
    e = str(res.get("error") or "执行失败").strip()
    return (e.splitlines()[0] if e else "执行失败")[:800]


def _base_args(kw: dict) -> Optional[dict]:
    np_ = str(kw.get("node_path") or "").strip()
    if not np_:
        return None
    return {"node_path": np_, "parm_name": str(kw.get("parm_name") or "").strip(), "candidates": list(CODE_PARMS)}


def read_node_code(ctx, kw: dict) -> dict:
    a = _base_args(kw)
    if a is None:
        return {"success": False, "error": "需要 node_path"}
    res = _hpy(ctx, args_prelude(a) + _READ_CODE)
    if not res.get("success"):
        return {"success": False, "error": _first_err(res)}
    v = res.get("value") or {}
    code = str(v.get("code") or "").replace("\r\n", "\n")
    with _LOCK:
        _READ[v.get("parm") or a["node_path"]] = _digest(code)
    total = len(code.split("\n")) if code else 0
    if not code:
        body = "（代码为空）"
        s = e = 0
    else:
        try:
            off = int(kw.get("offset") or 1)
        except (TypeError, ValueError):
            off = 1
        try:
            lim = int(kw.get("limit") or 400)
        except (TypeError, ValueError):
            lim = 400
        body, s, e = numbered(code, off, lim)
    head = "%s（%s，共 %d 行%s）" % (v.get("parm"), v.get("lang"), total,
                                  "" if (s <= 1 and e >= total) else "，显示第 %d-%d 行" % (s, e))
    if v.get("locked_hda"):
        head += "\n注意：节点在锁定的 HDA %s 内部，修改时需要 allow_hda_edit=true。" % v["locked_hda"]
    return {"success": True, "result": head + "\n" + body}


def edit_node_code(ctx, kw: dict) -> dict:
    a = _base_args(kw)
    old, new = kw.get("old_string"), kw.get("new_string")
    if a is None or old is None or new is None:
        return {"success": False, "error": "需要 node_path、old_string、new_string"}
    old, new = str(old).replace("\r\n", "\n"), str(new).replace("\r\n", "\n")
    # 先读当前代码（不登记读状态），确认读过且读后未变
    res = _hpy(ctx, args_prelude(a) + _READ_CODE)
    if not res.get("success"):
        return {"success": False, "error": _first_err(res)}
    v = res.get("value") or {}
    parm = v.get("parm") or a["node_path"]
    code = str(v.get("code") or "").replace("\r\n", "\n")
    with _LOCK:
        seen = _READ.get(parm)
    if seen is None:
        return {"success": False, "error": "还没读过 %s。请先 read_node_code 拿到原文，再照原文写 old_string。" % parm}
    if seen != _digest(code):
        return {"success": False, "error": "%s 的代码在你读取之后被改过。请重新 read_node_code 再改。" % parm}
    out, msg, line_no = apply_edit(code, old, new, bool(kw.get("replace_all")))
    if out is None:
        return {"success": False, "error": msg}
    wa = dict(a, expect=_digest(code), new_code=out, allow_hda_edit=bool(kw.get("allow_hda_edit")))
    w = _hpy(ctx, args_prelude(wa) + _WRITE_CODE, undo_label="Houdini Agent: edit_node_code")
    if not w.get("success"):
        err = _first_err(w)
        if "HDA_LOCKED:" in err:
            hda = err.split("HDA_LOCKED:", 1)[1].strip()
            return {"success": False, "error": "节点在锁定的 HDA %s 内部，代码没有改。确认要改这个 HDA 实例时，"
                                               "加 allow_hda_edit=true 再调用。" % hda}
        return {"success": False, "error": err}
    wv = w.get("value") or {}
    if wv.get("stale"):
        return {"success": False, "error": "%s 的代码刚被改过。请重新 read_node_code 再改。" % parm}
    with _LOCK:
        _READ[parm] = _digest(out)
    # 回显改动附近几行（新代码的行号），省一次再读
    new_lines = new.count("\n") + 1
    ctx_text, _, _ = numbered(out, max(1, line_no - 3), new_lines + 6)
    parts = ["已修改 %s：%s（首处在第 %d 行）" % (parm, msg, line_no), ctx_text]
    if wv.get("unlocked"):
        parts.append("已解锁 HDA 实例 %s；改动只在这个实例里，要写回资产定义需另行保存 HDA。" % wv["unlocked"])
    if wv.get("errors"):
        parts.append("节点当前报错（可能是上次 cook 的结果，用 check_errors 确认）：\n" + "\n".join(wv["errors"]))
    return {"success": True, "result": "\n".join(parts)}


_HANDLERS = {"read_node_code": read_node_code, "edit_node_code": edit_node_code}


def handle(ctx, name: str, kw: dict):
    fn = _HANDLERS.get(name)
    if fn is None:
        return None
    return fn(ctx, kw or {})
