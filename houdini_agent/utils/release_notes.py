# -*- coding: utf-8 -*-
"""更新日志（帮助 › 更新日志 的「新功能」对话框）：读 docs/release_notes.json（打包后在 _MEIPASS/docs）。
官网 /help/release-notes/ 由 tools/build_help_site.py 从同一个文件生成。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

KINDS = ("added", "improved", "fixed")


def notes_path() -> Path:
    mei = getattr(sys, "_MEIPASS", None)
    if mei and (Path(mei) / "docs" / "release_notes.json").is_file():
        return Path(mei) / "docs" / "release_notes.json"
    return Path(__file__).resolve().parents[2] / "docs" / "release_notes.json"


def load(lang="zh"):
    """[{version, date, added:[str], improved:[str], fixed:[str]}]，按文件顺序（最新在前）。"""
    lang = "en" if lang == "en" else "zh"
    data = json.loads(notes_path().read_text(encoding="utf-8"))
    out = []
    for r in data.get("releases", []):
        row = {"version": r["version"], "date": r["date"]}
        for k in KINDS:
            row[k] = [str(it.get(lang) or it.get("zh") or "") for it in r.get(k, []) or []]
        out.append(row)
    return out
