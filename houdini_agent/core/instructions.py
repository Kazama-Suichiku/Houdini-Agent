# -*- coding: utf-8 -*-
"""说明文件（对齐 Claude Code 的 CLAUDE.md 体系）。

加载顺序（宽 → 窄，全部拼接、不覆盖；越靠近 .hip 的越后读）：
  1. 用户级：规则编辑器里启用的规则（config/user_rules.json + rules/*.md）
             <base>/HOUDINI_AGENT.md、<base>/rules/*.md
  2. 项目级：从文件系统根一路向下到 .hip 所在目录，每层读
             HOUDINI_AGENT.md、.houdini_agent/HOUDINI_AGENT.md、HOUDINI_AGENT.local.md
             以及 .houdini_agent/rules/*.md；整条链上没有任何 HOUDINI_AGENT.md 时改读 AGENTS.md
- `@path` 导入：相对导入它的文件解析，最多 4 跳；代码块与行内代码里的 @ 不算导入。
- HTML 注释 <!-- --> 注入前剥掉；单文件上限 40,000 字符。
- 作为系统上下文每轮注入（压缩后从磁盘重新读取，不会丢）。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Set, Tuple

from .memory_files import base_dir

MAX_FILE_CHARS = 40000
MAX_IMPORT_DEPTH = 4
NAME = "HOUDINI_AGENT.md"
LOCAL_NAME = "HOUDINI_AGENT.local.md"
FALLBACK_NAME = "AGENTS.md"

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_FENCE = re.compile(r"```.*?```", re.S)
_IMPORT = re.compile(r"(?<![\w`])@((?:[A-Za-z]:)?[^\s`'\"]+)")


def _strip_comments(text: str) -> str:
    out, last = [], 0
    for m in _FENCE.finditer(text):
        out.append(_COMMENT.sub("", text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(_COMMENT.sub("", text[last:]))
    return "".join(out)


def _imports(text: str) -> List[str]:
    plain = _FENCE.sub("", text)
    plain = re.sub(r"`[^`\n]*`", "", plain)
    return [m.group(1).rstrip(".,;:)") for m in _IMPORT.finditer(plain)]


def _read(path: Path, seen: Set[str], depth: int = 0) -> List[Tuple[Path, str]]:
    key = str(path.resolve()).lower()
    if key in seen or not path.is_file():
        return []
    seen.add(key)
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return []
    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS] + "\n…（文件超过 %d 字符，已截断）" % MAX_FILE_CHARS
    out = [(path, _strip_comments(text).strip())]
    if depth < MAX_IMPORT_DEPTH:
        for ref in _imports(text):
            p = Path(ref).expanduser()
            if not p.is_absolute():
                p = path.parent / p
            out += _read(p, seen, depth + 1)
    return out


def _chain(hip: str) -> List[Path]:
    if not hip:
        return []
    try:
        d = Path(hip).expanduser().resolve().parent
    except Exception:
        return []
    if not d.exists():
        return []
    return list(reversed([d] + list(d.parents)))


def user_files() -> List[Path]:
    b = base_dir()
    return [b / NAME] + sorted((b / "rules").glob("*.md"))


def project_files(hip: str) -> List[Path]:
    chain = _chain(hip)
    has_main = any((d / NAME).is_file() or (d / ".houdini_agent" / NAME).is_file() for d in chain)
    files: List[Path] = []
    for d in chain:
        if has_main:
            files += [d / NAME, d / ".houdini_agent" / NAME]
        else:
            files.append(d / FALLBACK_NAME)
        files.append(d / LOCAL_NAME)
        rd = d / ".houdini_agent" / "rules"
        if rd.is_dir():
            files += sorted(rd.glob("*.md"))
    return files


def loaded_files(hip: str = "") -> List[Tuple[str, Path, int]]:
    """UI 展示：(作用域, 路径, 字符数)，只含实际存在的文件（含 @ 导入）。"""
    out, seen = [], set()
    for scope, paths in (("user", user_files()), ("project", project_files(hip))):
        for p in paths:
            for fp, text in _read(p, seen):
                out.append((scope, fp, len(text)))
    return out


def build(hip: str = "") -> str:
    """拼好的说明上下文；没有任何内容时返回空串。"""
    seen: Set[str] = set()
    parts: List[str] = []
    try:
        from houdini_agent.utils.rules_manager import get_rules_for_prompt
        ui_rules = get_rules_for_prompt()
    except Exception:
        ui_rules = ""
    if ui_rules:
        parts.append(ui_rules)
    for scope, paths in (("用户级", user_files()), ("项目级", project_files(hip))):
        for p in paths:
            for fp, text in _read(p, seen):
                if text:
                    parts.append("<instructions scope=\"%s\" path=\"%s\">\n%s\n</instructions>" % (scope, fp, text))
    if not parts:
        return ""
    return ("# 用户与项目说明\n以下内容来自用户的规则与说明文件（HOUDINI_AGENT.md 等），"
            "必须遵守；与系统默认做法冲突时以这里为准（安全规则除外）。\n\n" + "\n\n".join(parts))
