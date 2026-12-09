# -*- coding: utf-8 -*-
"""把可复用的 Houdini 工作流沉淀为用户 Skill：create_skill / update_skill。

写入标准用户 skill 根目录（houdini_agent.skills.get_user_skill_root()：
<用户数据目录>/skills，见 utils/app_dirs），
格式遵循 Agent Skills 开放标准（SKILL.md + references/），校验规则与
加载器 _validate_skill_md 完全一致。写入后 reload_skills()，本会话即可
run_skill(skill_name=...) 调用；系统提示里的 skill 列表从下个会话起才包含它。

内置 skill 优先：与内置同名的 create 被拒绝；update 只允许用户 skill。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, Optional

MAX_BODY_CHARS = 60000
MAX_REF_CHARS = 200000
MAX_REFS = 20
_REF_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,80}$")
_REF_EXTS = {".md", ".txt", ".py", ".vfl", ".vex", ".json", ".yaml", ".yml", ".csv", ".usda", ".hscript"}


TOOLS = [
    {"type": "function", "function": {
        "name": "create_skill",
        "description": (
            "把一个可复用的 Houdini 工作流/技巧沉淀为用户 Skill（SKILL.md，Agent Skills 开放标准），"
            "以后任何会话都可以用 run_skill(skill_name=...) 加载这份指令。"
            "何时使用：完成了一个可复用的 Houdini 工作流（多步节点搭建、调参套路、管线脚本、"
            "或刚做好的 HDA 的使用方法）后，主动询问用户是否要把它保存为 Skill；用户同意或明确要求时再调用。"
            "不要为一次性操作创建 skill；不要写入任何机密。"
            "name 用小写 kebab-case（如 rbd-fracture-setup），不得与已有 skill 重名（已存在请用 update_skill）。"
            "description 写清『做什么 + 什么时候用』（≤1024 字符），它决定以后能否被正确触发。"
            "body 是 Markdown 指令正文：步骤、关键节点类型与参数、注意事项、验证方法。"
            "较长的参考资料（参数表、VEX 片段、脚本）放 references，正文里按文件名引用。"
        ),
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "skill 名：小写字母/数字/连字符，≤64，不以 - 开头结尾，无 --"},
            "description": {"type": "string", "description": "做什么 + 何时使用（≤1024 字符）"},
            "body": {"type": "string", "description": "SKILL.md 的 Markdown 指令正文"},
            "references": {"type": "object", "additionalProperties": {"type": "string"},
                           "description": "可选：{文件名: 内容}，写到 references/ 下（如 {\"PARMS.md\": \"...\"}）"},
        }, "required": ["name", "description", "body"]}}},
    {"type": "function", "function": {
        "name": "update_skill",
        "description": (
            "更新一个【用户】Skill（create_skill 创建的；内置 skill 不可改）。"
            "给出的 description / body 整体替换原值（不是追加——先 run_skill 读出原文再改）；"
            "references 中给出的文件覆盖写入，未提及的文件保留。"
        ),
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "要更新的用户 skill 名"},
            "description": {"type": "string", "description": "新的 description（整体替换，可省略）"},
            "body": {"type": "string", "description": "新的 Markdown 正文（整体替换，可省略）"},
            "references": {"type": "object", "additionalProperties": {"type": "string"},
                           "description": "可选：{文件名: 内容}，覆盖写入 references/"},
        }, "required": ["name"]}}},
]

READONLY: set = set()
CONFIRM = {"create_skill", "update_skill"}
DEFERRED: set = set()

_NAMES = {"create_skill", "update_skill"}


# ---------------- helpers ----------------

def _skills():
    import houdini_agent.skills as sk
    return sk


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def _render_skill_md(name: str, description: str, body: str, created: str = "") -> str:
    # JSON 字符串是合法的 YAML 双引号标量——无需 pyyaml 也能安全转义任意文本
    lines = [
        "---",
        "name: %s" % name,
        "description: %s" % json.dumps(description, ensure_ascii=False),
        "metadata:",
        "  origin: %s" % json.dumps("user-created", ensure_ascii=False),
        "  created: %s" % json.dumps(created or time.strftime("%Y-%m-%d"), ensure_ascii=False),
        "---",
        "",
        body.strip(),
        "",
    ]
    return "\n".join(lines)


def _validate(name: str, description: str, body: str) -> list:
    errs = list(_skills()._validate_skill_md(name, {"name": name, "description": description}))
    if "\n" in description or "\r" in description:
        # 允许多行会破坏极简 fallback 解析器——统一要求单行
        errs.append("description 必须是单行文本")
    if not body.strip():
        errs.append("body 不能为空")
    elif len(body) > MAX_BODY_CHARS:
        errs.append("body 超过 %d 字符（长资料请放 references）" % MAX_BODY_CHARS)
    if body.lstrip().startswith("---"):
        errs.append("body 不要以 --- 开头（frontmatter 由工具生成）")
    return errs


def _validate_refs(refs: Any) -> (Optional[Dict[str, str]], list):
    if refs in (None, "", {}):
        return {}, []
    if isinstance(refs, str):
        try:
            refs = json.loads(refs)
        except Exception:
            return None, ["references 必须是 {文件名: 内容} 对象"]
    if not isinstance(refs, dict):
        return None, ["references 必须是 {文件名: 内容} 对象"]
    errs = []
    if len(refs) > MAX_REFS:
        errs.append("references 最多 %d 个文件" % MAX_REFS)
    out = {}
    for fn, content in refs.items():
        fn = str(fn).strip()
        if fn.startswith("references/"):
            fn = fn[len("references/"):]
        if not _REF_NAME_RE.match(fn) or ".." in fn:
            errs.append("references 文件名非法（只能是单层文件名）: %r" % fn)
            continue
        if Path(fn).suffix.lower() not in _REF_EXTS:
            errs.append("references 文件扩展名不支持: %r（可用 %s）" % (fn, " ".join(sorted(_REF_EXTS))))
            continue
        content = "" if content is None else str(content)
        if len(content) > MAX_REF_CHARS:
            errs.append("references/%s 超过 %d 字符" % (fn, MAX_REF_CHARS))
            continue
        out[fn] = content
    return out, errs


def _is_user_skill(rec: dict, root: Path) -> bool:
    if rec.get("source") == "user":
        return True
    d = rec.get("dir")
    try:
        Path(d).resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


def _reload_and_check(name: str):
    sk = _skills()
    sk.reload_skills()
    return sk._registry.get(name)


def _usage(name: str) -> str:
    return ("调用方式：run_skill(skill_name=\"%s\")（读取正文）；"
            "run_skill(skill_name=\"%s\", resource=\"references/<文件>\")（读取参考文件）。\n"
            "注意：系统提示中的 skill 列表从下一个会话起才会包含它；本会话请直接用 run_skill 调用。"
            % (name, name))


# ---------------- tools ----------------

def _create(ctx: Any, kw: dict) -> dict:
    sk = _skills()
    name = str(kw.get("name") or "").strip()
    description = str(kw.get("description") or "").strip()
    body = str(kw.get("body") or "")
    errs = _validate(name, description, body)
    refs, ref_errs = _validate_refs(kw.get("references"))
    errs += ref_errs
    if errs:
        return {"success": False, "error": "Skill 校验失败：\n- " + "\n- ".join(errs)}

    sk._load_all()
    if name in sk._registry:
        rec = sk._registry[name]
        if str(rec.get("source") or "").startswith("plugin:"):
            return {"success": False, "error": "插件 %s 已带同名 skill「%s」，请换一个名字。" % (rec["source"][7:], name)}
        return {"success": False, "error": "skill「%s」已存在，如需修改请用 update_skill。" % name}

    root = sk.get_user_skill_root(create=True)
    d = root / name
    if d.exists():
        return {"success": False, "error": "目录已存在但未能加载（可能是损坏的 skill）：%s。"
                                           "请换个名字或让用户手动检查该目录。" % d}
    try:
        d.mkdir(parents=True)
        _atomic_write(d / "SKILL.md", _render_skill_md(name, description, body))
        for fn, content in refs.items():
            _atomic_write(d / "references" / fn, content)
        # 回读校验：与加载器走同一套解析
        parsed, perr = sk._parse_skill_md(d / "SKILL.md")
        if parsed is None:
            raise ValueError("回读解析失败: %s" % perr)
        verrs = sk._validate_skill_md(name, parsed["frontmatter"])
        if verrs:
            raise ValueError("回读校验失败: %s" % "; ".join(verrs))
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        return {"success": False, "error": "写入 skill 失败: %s" % e}

    rec = _reload_and_check(name)
    if rec is None:
        return {"success": False, "error": "skill 已写入 %s 但加载器未注册它（查看控制台 [Skills] 日志）。" % d}
    toast = getattr(ctx, "app_toast", None)
    if toast:
        try:
            toast("已创建 Skill：%s" % name)
        except Exception:
            pass
    files = ["SKILL.md"] + ["references/%s" % f for f in refs]
    return {"success": True, "skill_name": name, "path": str(d),
            "result": "已创建用户 Skill「%s」\n位置：%s\n文件：%s\n%s"
                      % (name, d, ", ".join(files), _usage(name))}


def _update(ctx: Any, kw: dict) -> dict:
    sk = _skills()
    name = str(kw.get("name") or "").strip()
    if not name:
        return {"success": False, "error": "name 不能为空"}
    sk._load_all()
    rec = sk._registry.get(name)
    root = sk.get_user_skill_root()
    if rec is None:
        return {"success": False, "error": "没有名为「%s」的 skill（用 create_skill 新建）。" % name}
    if not _is_user_skill(rec, root):
        return {"success": False, "error": "「%s」是内置或外部目录的 skill，不可修改；只能更新 create_skill 创建的用户 skill。" % name}
    has_desc = kw.get("description") is not None and str(kw.get("description")).strip() != ""
    has_body = kw.get("body") is not None and str(kw.get("body")).strip() != ""
    if not (has_desc or has_body or kw.get("references")):
        return {"success": False, "error": "至少给出 description、body、references 之一"}
    fm = rec.get("frontmatter") or {}
    description = str(kw.get("description")).strip() if has_desc else str(fm.get("description") or "")
    body = str(kw.get("body")) if has_body else str(rec.get("body") or "")
    errs = _validate(name, description, body)
    refs, ref_errs = _validate_refs(kw.get("references"))
    errs += ref_errs
    if errs:
        return {"success": False, "error": "Skill 校验失败：\n- " + "\n- ".join(errs)}

    d = Path(rec["dir"])
    md = d / "SKILL.md"
    try:
        backup = md.read_text(encoding="utf-8")
    except Exception:
        backup = None
    created = ""
    meta = fm.get("metadata")
    if isinstance(meta, dict):
        created = str(meta.get("created") or "")
    try:
        _atomic_write(md, _render_skill_md(name, description, body, created=created))
        parsed, perr = sk._parse_skill_md(md)
        if parsed is None or sk._validate_skill_md(name, parsed["frontmatter"]):
            raise ValueError(perr or "回读校验失败")
        for fn, content in refs.items():
            _atomic_write(d / "references" / fn, content)
    except Exception as e:
        if backup is not None:
            _atomic_write(md, backup)
        return {"success": False, "error": "更新失败（已回滚 SKILL.md）: %s" % e}

    if _reload_and_check(name) is None:
        return {"success": False, "error": "已写入但加载器未注册（查看 [Skills] 日志）：%s" % d}
    changed = [x for x, f in (("description", has_desc), ("body", has_body)) if f]
    changed += ["references/%s" % f for f in refs]
    return {"success": True, "skill_name": name, "path": str(d),
            "result": "已更新用户 Skill「%s」：%s\n%s" % (name, ", ".join(changed), _usage(name))}


def handle(ctx: Any, name: str, kw: dict):
    if name not in _NAMES:
        return None
    if name == "create_skill":
        return _create(ctx, kw or {})
    return _update(ctx, kw or {})
