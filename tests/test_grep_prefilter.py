# -*- coding: utf-8 -*-
"""grep_files 多文件时先按字节预筛：结果与逐文件扫描一致；非 ASCII 模式（GBK 文件）不被预筛漏掉。"""
from houdini_agent.core.app_tools.file_ops import grep_files


def test_prefilter_keeps_matches_and_gbk(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.cpp").write_text("int UndoBufferSize = 256;\n", encoding="utf-8")
    (tmp_path / "a" / "y.cpp").write_text("nothing here\n", encoding="utf-8")
    (tmp_path / "b.h").write_text("// undobuffersize lower\n", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\0\0UndoBufferSize")
    (tmp_path / "gbk.txt").write_bytes("撤销缓冲上限\n".encode("gbk"))

    r = grep_files({"pattern": "UndoBufferSize", "path": str(tmp_path)})
    assert r["success"] and "x.cpp" in r["result"] and "b.h" not in r["result"] and "bin.dat" not in r["result"]

    r = grep_files({"pattern": "undobuffersize", "path": str(tmp_path), "ignore_case": True, "glob": "*.{cpp,h}"})
    assert "x.cpp" in r["result"] and "b.h" in r["result"]

    r = grep_files({"pattern": "撤销缓冲", "path": str(tmp_path)})
    assert "gbk.txt" in r["result"]
