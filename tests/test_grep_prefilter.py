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


def test_prefilter_agrees_with_line_search(tmp_path):
    """多文件时的字节预筛不能漏掉逐行匹配能命中的文件。"""
    (tmp_path / "other.txt").write_text("zzz\n", encoding="utf-8")
    f = tmp_path / "x.txt"
    for data, pattern in (
            (b"a = 1\nimport foo\nb\n", "^import foo"), (b"a\r\nimport foo\r\nb\r\n", "import foo$"),
            (b"a\nimport foo\nb", r"import foo\Z"), (b"x\nfoo\n", r"(?<!\s)foo"), (b"foo\nx", r"foo(?!\s)"),
            ("a中b\n".encode(), "a.b"), ("name=值;\n".encode(), r"name=\w;")):
        f.write_bytes(data)
        r = grep_files({"pattern": pattern, "path": str(tmp_path)})
        assert "x.txt" in r["result"] and "other.txt" not in r["result"], pattern


def test_glob_braces_and_sets_without_slash(tmp_path):
    from houdini_agent.core.app_tools.file_ops import glob_files
    for n in ("a.png", "b.EXR", "c.txt", "img1.jpg"):
        (tmp_path / n).write_text("x", encoding="utf-8")

    def names(pat):
        r = glob_files({"pattern": pat, "path": str(tmp_path)})["result"]
        return {n for n in ("a.png", "b.EXR", "c.txt", "img1.jpg") if n in r}
    assert names("*.{png,exr}") == {"a.png", "b.EXR"}
    assert names("[ab].*") == {"a.png", "b.EXR"} and names("[!ab].txt") == {"c.txt"}
    assert names("{img?.jpg,*.txt}") == {"img1.jpg", "c.txt"}
