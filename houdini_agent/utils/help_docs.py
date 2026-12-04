# -*- coding: utf-8 -*-
"""应用内帮助中心的数据：houdini_agent/help/topics.json + help/<lang>/<article>.md（随应用打包，离线可用）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

HELP_DIR = Path(__file__).resolve().parents[1] / "help"
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_RE = re.compile(r"[`*_>#|]+")


def _article(lang, aid):
    p = HELP_DIR / lang / (aid + ".md")
    if not p.is_file() and lang != "zh":
        p = HELP_DIR / "zh" / (aid + ".md")
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
    lines = text.split("\n")
    title = aid
    if lines and lines[0].startswith("# "):
        title = lines[0][2:].strip()
        text = "\n".join(lines[1:]).lstrip("\n")
    summary = ""
    for para in text.split("\n\n"):
        para = para.strip()
        if para and not para.startswith(("#", "|", "-", "1.", "```")):
            summary = _MD_RE.sub("", _LINK_RE.sub(r"\1", para)).replace("\n", " ").strip()
            break
    return {"id": aid, "title": title, "summary": summary, "body": text}


def load(lang="zh"):
    """返回 {"topics": [{id, icon, title, desc, articles: [{id, title, summary, body}]}]}；缺文件的文章跳过。"""
    lang = "en" if lang == "en" else "zh"
    spec = json.loads((HELP_DIR / "topics.json").read_text(encoding="utf-8"))
    topics = []
    for t in spec.get("topics", []):
        arts = [a for a in (_article(lang, aid) for aid in t.get("articles", [])) if a]
        if not arts:
            continue
        topics.append({"id": t["id"], "icon": t.get("icon", ""), "title": t.get(lang) or t.get("zh"),
                       "desc": t.get("desc_" + lang) or t.get("desc_zh", ""), "articles": arts})
    return {"topics": topics}
