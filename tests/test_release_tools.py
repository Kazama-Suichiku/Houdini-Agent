# -*- coding: utf-8 -*-
"""发版工具：可复现的压缩包、只传变化部分的上传、复用运行环境的判断。"""
import hashlib
import importlib.util
import json
import os
import random
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    p = ROOT / rel
    spec = importlib.util.spec_from_file_location(p.stem, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tree(root, files):
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


def test_zip_does_not_depend_on_file_times(tmp_path):
    ra = load("tools/repro_archive.py")
    files = {"b/x.py": b"print(1)\n", "a.txt": b"hello" * 100}
    one, two = tree(tmp_path / "one", files), tree(tmp_path / "two", dict(reversed(files.items())))
    os.utime(two / "a.txt", (1_600_000_000, 1_600_000_000))
    ra.write_zip(ra.walk(one), tmp_path / "1.zip", "hagent/")
    ra.write_zip(ra.walk(two), tmp_path / "2.zip", "hagent/")
    assert (tmp_path / "1.zip").read_bytes() == (tmp_path / "2.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "1.zip") as zf:
        assert zf.namelist() == ["hagent/a.txt", "hagent/b/x.py"]
        assert zf.testzip() is None
        assert zf.read("hagent/b/x.py") == b"print(1)\n"


def test_stamp_follows_content(tmp_path):
    ra = load("tools/repro_archive.py")
    tree(tmp_path, {"a": b"1", "b": b"1", "c": b"2"})
    ra.stamp(tmp_path)
    t = {n: (tmp_path / n).stat().st_mtime for n in "abc"}
    assert t["a"] == t["b"] != t["c"]


def rebuild(ops, fresh, old):
    out, pos = [], 0
    for off, n in ops:
        if off < 0:
            out.append(fresh[pos:pos + n])
            pos += n
        else:
            out.append(old[off:off + n])
    assert pos == len(fresh)
    return b"".join(out)


def test_delta_sends_only_changed_parts():
    pytest.importorskip("numpy")
    up = load("deploy/upload_installer.py")
    rnd = random.Random(1)
    old = rnd.randbytes(3_000_000)
    new = old[:1_000_000] + b"inserted" * 50 + old[1_000_000:2_000_000] + old[2_100_000:]
    ops, fresh = up.delta(new, old)
    assert rebuild(ops, fresh, old) == new
    assert len(fresh) < 600_000
    for a, b in ((b"", old), (old, b""), (b"abc", b"abc"), (b"x", old)):
        ops, fresh = up.delta(a, b)
        assert rebuild(ops, fresh, b) == a


def test_pick_base_needs_same_file_on_both_sides(tmp_path):
    up = load("deploy/upload_installer.py")
    tree(tmp_path, {"HoudiniAgent-Full-3.1.9.zip": b"1" * 9, "HoudiniAgent-Full-3.1.10.zip": b"1" * 10,
                    "HoudiniAgent-Full-3.1.11.zip": b"1" * 11, "HoudiniAgent-Patch-3.1.12.zip": b"1" * 12,
                    "HoudiniAgent-Full-3.1.13.zip": b"new"})
    remote = {"HoudiniAgent-Full-3.1.9.zip": 9, "HoudiniAgent-Full-3.1.10.zip": 10,
              "HoudiniAgent-Full-3.1.11.zip": 5, "HoudiniAgent-Patch-3.1.12.zip": 12}
    assert up.pick_base("HoudiniAgent-Full-3.1.13.zip", str(tmp_path), remote) == "HoudiniAgent-Full-3.1.10.zip"
    assert up.pick_base("HoudiniAgent-Full-3.1.13.zip", str(tmp_path), {}) == ""


def test_server_side_assembly(tmp_path):
    """服务器上运行的那段脚本：拼接、核对、一个文件多个名字；摘要不对时不动线上文件。"""
    pytest.importorskip("numpy")
    up = load("deploy/upload_installer.py")
    rnd = random.Random(2)
    old = rnd.randbytes(400_000)
    new = old[:200_000] + rnd.randbytes(100_000) + old[200_000:]
    ops, fresh = up.delta(new, old)
    work, www = tmp_path / "ha-upload-x", tmp_path / "www"
    parts = [fresh[i:i + 50_000] for i in range(0, len(fresh), 50_000)]
    tree(work, {"new.%d" % i: p for i, p in enumerate(parts)} | {"ops.json": json.dumps(ops).encode()})
    tree(www, {"a-1.0.0.zip": old, "a.zip": old})
    arg = {"work": str(work), "parts": len(parts), "dir": str(www), "base": str(www / "a-1.0.0.zip"),
           "names": ["a-1.0.1.zip", "a.zip"], "sha256": hashlib.sha256(new).hexdigest()}
    script = "import shutil; shutil.chown = lambda *a: None\n" + up._ASSEMBLE      # 测试机上没有 www-data

    def run(a):
        return subprocess.run([sys.executable, "-", json.dumps(a)], input=script.encode("utf-8"), capture_output=True).returncode

    assert run(dict(arg, sha256="0" * 64)) != 0
    assert (www / "a.zip").read_bytes() == old and sorted(os.listdir(www)) == ["a-1.0.0.zip", "a.zip"]
    assert run(arg) == 0
    assert (www / "a.zip").read_bytes() == (www / "a-1.0.1.zip").read_bytes() == new
    assert sorted(os.listdir(www)) == ["a-1.0.0.zip", "a-1.0.1.zip", "a.zip"]


def test_new_import_changes_runtime_key():
    be = load("tools/build_exe.py")
    a = be.imported_modules("import os\nfrom houdini_agent.x import y\nfrom . import z\n")
    assert a == {"os"}
    assert be.imported_modules("def f():\n    from PySide6 import QtCore\n") == {"PySide6.QtCore"}


def test_github_bundle_roundtrip(tmp_path):
    pytest.importorskip("numpy")
    gr = load("tools/github_release.py")
    rnd = random.Random(3)
    old = rnd.randbytes(1_000_000)
    new = old[:500_000] + b"changed" + old[500_000:]
    base = tree(tmp_path / "base", {"a-1.0.0.zip": old})
    src = tree(tmp_path / "src", {"a-1.0.1.zip": new, "b-1.0.1.zip": b"no base"})
    bundle, out = tmp_path / "x.delta", tmp_path / "out"
    out.mkdir()
    gr.pack([src / "a-1.0.1.zip", src / "b-1.0.1.zip"], {"a-1.0.1.zip": ("v1.0.0", base / "a-1.0.0.zip")}, bundle)
    assert bundle.stat().st_size < 400_000
    assert [p.read_bytes() for p in gr.unpack(bundle, base, out)] == [new, b"no base"]
    (base / "a-1.0.0.zip").write_bytes(old[::-1])
    with pytest.raises(SystemExit):
        gr.unpack(bundle, base, out)
