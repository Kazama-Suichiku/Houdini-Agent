# -*- coding: utf-8 -*-
"""打包桌面版 / 命令行版到 dist/：依赖没变时复用上次的运行环境，只换应用代码；变了才跑 PyInstaller。

应用代码（houdini_agent、shared 等）是以源文件放在 _internal 下的，不在 exe 里（见 installer/spec_common.py），
所以只改代码的版本，PyInstaller 每次打出来的运行环境逐字节相同，几分钟的分析是重复劳动。

能复用的条件（任何一条不满足就完整打包）：
  - 决定运行环境的输入没变：spec、入口脚本、图标、lib/、Python 和已装的包的版本、应用代码 import 了哪些模块、
    应用代码目录里的二进制文件；
  - dist/ 里上次的运行环境还是当时的样子（重新算指纹核对）。
build_installer.ps1 -Clean 会删掉 build/ 和 dist/，之后就是完整打包。

用法：
    python tools/build_exe.py <app|cli> [PyInstaller 的其它参数 ...]
    python tools/build_exe.py patch <输出.zip>     桌面版签名之后：写 _internal/RUNTIME_HASH，生成增量补丁包
"""

import ast
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "installer"), str(ROOT / "tools")]

TARGETS = {"app": ("HoudiniAgent.spec", "Houdini Agent"), "cli": ("hagent.spec", "hagent")}
OWN = ("houdini_agent", "shared")
_BINARY = (".dll", ".pyd", ".exe", ".so")


def _sources():
    for pkg in OWN:
        for dp, dns, fns in os.walk(ROOT / pkg):
            dns[:] = sorted(d for d in dns if d not in ("__pycache__", "node_modules"))
            for fn in sorted(fns):
                yield Path(dp) / fn


def imported_modules(source):
    """一段源码 import 的模块（不含应用自己的包和相对导入）。"""
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            out.update("%s.%s" % (node.module, a.name) for a in node.names)
    return {m for m in out if m.split(".")[0] not in OWN}


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def runtime_key(target):
    """决定运行环境的全部输入的摘要。"""
    spec = TARGETS[target][0]
    mods, parts = set(), [sys.version, sys.prefix]
    for p in _sources():
        if p.suffix == ".py":
            mods |= imported_modules(p.read_bytes())
        elif p.suffix.lower() in _BINARY:
            parts.append("%s %s" % (p.relative_to(ROOT).as_posix(), _sha(p)))
    parts += sorted(mods)
    parts += sorted({"%s==%s" % (d.metadata["Name"], d.version) for d in importlib.metadata.distributions()})
    files = [ROOT / spec, ROOT / "installer" / "spec_common.py", ROOT / "launcher.py", ROOT / "hagent.py",
             ROOT / "assets" / "houdini-agent.ico"]
    files += sorted(p for p in (ROOT / "lib").rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    parts += ["%s %s" % (p.relative_to(ROOT).as_posix(), _sha(p)) for p in files]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def runtime_state(dist):
    """dist 里运行环境（应用代码以外的文件）的指纹。exe 只看在不在：它构建后可能会被签名。"""
    from houdini_agent.utils.updater import PATCH_LAYER_ITEMS
    h = hashlib.sha256()
    for p in sorted(x for x in dist.rglob("*") if x.is_file()):
        rel = p.relative_to(dist).as_posix()
        if any(rel == i or rel.startswith(i + "/") for i in PATCH_LAYER_ITEMS):
            continue
        h.update(("%s %s\n" % (rel, "exe" if "/" not in rel and rel.endswith(".exe") else _sha(p))).encode("utf-8"))
    return h.hexdigest()


def refresh_own_code(dist, cli):
    """把 dist 里的应用代码整个换成当前源码，结果和 PyInstaller 打出来的一样。"""
    from houdini_agent.utils.updater import PATCH_LAYER_ITEMS
    from spec_common import compile_own_code, keep, own_datas
    internal = dist / "_internal"
    for item in PATCH_LAYER_ITEMS:
        p = dist / item
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    for src, dest in own_datas():
        src = Path(src)
        files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file())
        for f in files:
            rel = Path(dest) / (f.name if src.is_file() else f.relative_to(src))
            if keep("/" + rel.as_posix(), cli=cli):
                (internal / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, internal / rel)
    compile_own_code(str(dist))


def write_patch(dst):
    from houdini_agent.utils.updater import PATCH_LAYER_ITEMS, compute_runtime_hash
    from repro_archive import walk, write_zip
    dist = ROOT / "dist" / TARGETS["app"][1]
    rh = compute_runtime_hash(dist)
    (dist / "_internal" / "RUNTIME_HASH").write_text(rh + "\n", encoding="utf-8")
    write_zip([(f, rel) for f, rel in walk(dist)
               if any(rel == i or rel.startswith(i + "/") for i in PATCH_LAYER_ITEMS)], dst)
    print("运行时指纹 %s…，补丁包 %s（%d 字节）" % (rh[:16], dst, os.path.getsize(dst)))


def main(target, extra):
    spec, name = TARGETS[target]
    dist, stamp = ROOT / "dist" / name, ROOT / "build" / ("runtime-%s.json" % target)
    key = runtime_key(target)
    try:
        last = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    if last.get("key") == key and dist.is_dir() and last.get("state") == runtime_state(dist):
        print("依赖没变，复用上次的运行环境，只换应用代码：%s" % dist)
        refresh_own_code(dist, cli=target == "cli")
        return
    stamp.unlink(missing_ok=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", *extra, str(ROOT / spec)], cwd=ROOT, check=True)
    stamp.parent.mkdir(exist_ok=True)
    stamp.write_text(json.dumps({"key": key, "state": runtime_state(dist)}), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "patch":
        write_patch(sys.argv[2])
        sys.exit()
    if len(sys.argv) < 2 or sys.argv[1] not in TARGETS:
        raise SystemExit(__doc__)
    try:
        main(sys.argv[1], sys.argv[2:])
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)
