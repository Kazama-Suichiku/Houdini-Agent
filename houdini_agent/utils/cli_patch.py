# -*- coding: utf-8 -*-
"""命令行版 hagent 的增量更新：构建补丁包、读本机运行时指纹、暂存和应用补丁。

只用标准库：hagent.py 启动时（还没导入 houdini_agent）按文件路径加载本文件来应用暂存的补丁，
构建脚本（Windows 的 build_installer.ps1、Linux 的 tools/build_cli_linux.sh）也直接把它当脚本运行。

一个命令行包分两层：
  运行时  hagent.exe / 独立 Python / 第三方依赖……  变了只能下完整包
  程序层  LAYERS 里列出的路径（应用代码、VERSION 等）    补丁包只装这一层
构建时把运行时的指纹写进 _internal/RUNTIME_HASH，并在下载目录旁放一份说明
HoudiniAgent-CLI-<版本>-<平台>.json：{version, platform, runtime_hash, items, patch: {name, size, sha256}}。
本机 RUNTIME_HASH 和新版本的一致，就只下补丁包（几 MB），否则下完整包。

补丁先解压到 <安装目录>/_update_staged/new，写好 ready.json 才算暂存完成；应用时把 items 里的旧路径
挪到 _update_staged/bak、新路径挪进来，中途出错按原路挪回，下次启动再试。

构建：python cli_patch.py build <包目录> <win64|linux-x64> <版本> <输出目录>
"""

import hashlib
import json
import os
import shutil
import sys
import tarfile
import zipfile

LAYERS = {
    "win64": (
        "_internal/VERSION",
        "_internal/RUNTIME_HASH",
        "_internal/houdini_agent",
        "_internal/bridge_payload",
        "_internal/shared",
        "_internal/docs",
    ),
    # Linux 包的 _internal 整个是程序层（hagent.py 也在里面），运行时是 python/ 和启动脚本
    "linux-x64": ("_internal",),
}
STAGE = "_update_staged"
READY = "ready.json"
# 不算进运行时指纹：用户数据、更新暂存、npm 启动器的标记、运行时自己生成的字节码
_SKIP_TOP = (STAGE, "config", "cache")
_SKIP_NAMES = (".hagent-ready",)


def platform_key():
    return "win64" if sys.platform == "win32" else "linux-x64"


def patch_name(version, plat):
    return "HoudiniAgent-CLI-Patch-%s-%s.%s" % (version, plat, "zip" if plat == "win64" else "tar.gz")


def info_name(version, plat):
    return "HoudiniAgent-CLI-%s-%s.json" % (version, plat)


def full_name(version, plat):
    return "HoudiniAgent-CLI-%s-%s.%s" % (version, plat, "zip" if plat == "win64" else "tar.gz")


def _in_layer(rel, items):
    return any(rel == it or rel.startswith(it + "/") for it in items)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def runtime_hash(root, items):
    """运行时指纹：程序层以外所有文件的 路径|大小|sha256，排序后再取 sha256。"""
    lines = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d != "__pycache__")
        rel_dir = os.path.relpath(dp, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        if not rel_dir:
            dns[:] = [d for d in dns if d not in _SKIP_TOP]
        for fn in sorted(fns):
            rel = rel_dir + fn
            if fn in _SKIP_NAMES or fn.endswith(".pyc") or _in_layer(rel, items):
                continue
            full = os.path.join(dp, fn)
            lines.append("%s|%d|%s" % (rel, os.path.getsize(full), _sha256(full)))
    h = hashlib.sha256()
    for line in sorted(lines):
        h.update((line + "\n").encode("utf-8"))
    return h.hexdigest()


def local_runtime_hash(root):
    try:
        with open(os.path.join(root, "_internal", "RUNTIME_HASH"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def read_version(root):
    try:
        with open(os.path.join(root, "_internal", "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


# ------------------------------------------------------------------ 构建

def _layer_files(root, items):
    for it in items:
        p = os.path.join(root, *it.split("/"))
        if os.path.isfile(p):
            yield p, it
        elif os.path.isdir(p):
            for dp, dns, fns in os.walk(p):
                dns[:] = sorted(dns)
                for fn in sorted(fns):
                    full = os.path.join(dp, fn)
                    yield full, os.path.relpath(full, root).replace(os.sep, "/")


def build(pkg_dir, plat, version, out_dir):
    """写 _internal/RUNTIME_HASH，生成补丁包和说明 json。返回说明 dict。"""
    items = LAYERS[plat]
    rh = runtime_hash(pkg_dir, items)
    with open(os.path.join(pkg_dir, "_internal", "RUNTIME_HASH"), "w", encoding="utf-8", newline="\n") as f:
        f.write(rh + "\n")
    if read_version(pkg_dir) != version:
        raise SystemExit("包里的 _internal/VERSION 是 %r，不是 %s" % (read_version(pkg_dir), version))
    os.makedirs(out_dir, exist_ok=True)
    archive = os.path.join(out_dir, patch_name(version, plat))
    if plat == "win64":
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for full, rel in _layer_files(pkg_dir, items):
                zf.write(full, rel)
    else:
        with tarfile.open(archive, "w:gz", compresslevel=6) as tf:
            for full, rel in _layer_files(pkg_dir, items):
                tf.add(full, rel, recursive=False)
    info = {"version": version, "platform": plat, "runtime_hash": rh, "items": list(items),
            "patch": {"name": os.path.basename(archive), "size": os.path.getsize(archive), "sha256": _sha256(archive)}}
    with open(os.path.join(out_dir, info_name(version, plat)), "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, indent=2)
        f.write("\n")
    return info


# ------------------------------------------------------------------ 解压、暂存、应用

def _safe_members(names):
    for n in names:
        n = n.replace("\\", "/")
        if n.startswith("/") or ".." in n.split("/") or ":" in n:
            raise ValueError("补丁包里有不安全的路径：%s" % n)


def extract(archive, into):
    os.makedirs(into, exist_ok=True)
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            _safe_members(zf.namelist())
            zf.extractall(into)
    else:
        with tarfile.open(archive, "r:gz") as tf:
            members = tf.getmembers()
            _safe_members(m.name for m in members)
            if any(not (m.isfile() or m.isdir()) for m in members):
                raise ValueError("补丁包里有链接或特殊文件")
            try:
                tf.extractall(into, filter="data")
            except TypeError:                          # 3.12 之前没有 filter 参数
                tf.extractall(into)


def stage(root, archive, info):
    """把补丁解压到 <root>/_update_staged/new 并写 ready.json。已有的暂存会被替换。"""
    st = os.path.join(root, STAGE)
    shutil.rmtree(st, ignore_errors=True)
    tmp = os.path.join(st, "new.tmp")
    extract(archive, tmp)
    got = read_version(tmp)
    if got != info["version"]:
        shutil.rmtree(st, ignore_errors=True)
        raise ValueError("补丁包的版本是 %r，不是 %s" % (got, info["version"]))
    os.replace(tmp, os.path.join(st, "new"))
    with open(os.path.join(st, READY), "w", encoding="utf-8") as f:
        json.dump({"version": info["version"], "items": list(info["items"])}, f)


def replace_layer(target, src_root, items):
    """把 src_root 里的程序层直接装进 target（target 不在运行，例如 npm 缓存里新建的版本目录）。"""
    for it in items:
        dst = os.path.join(target, *it.split("/"))
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        elif os.path.exists(dst):
            os.remove(dst)
        src = os.path.join(src_root, *it.split("/"))
        if os.path.exists(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)


def apply_staged(root):
    """应用暂存的补丁。返回 (新版本 | None, 错误 | None)；没有暂存时 (None, None)。
    失败时已挪动的路径全部挪回，暂存保留，下次启动再试。"""
    st = os.path.join(root, STAGE)
    marker = os.path.join(st, READY)
    if not os.path.isfile(marker):
        if os.path.isdir(st) and not os.path.isdir(os.path.join(st, "lock")):
            shutil.rmtree(st, ignore_errors=True)      # 没下完的残留
        return None, None
    lock = os.path.join(st, "lock")
    try:
        os.mkdir(lock)                                 # 同时启动的两个 hagent 只让一个来换
    except OSError:
        return None, None
    done = []
    try:
        with open(marker, encoding="utf-8") as f:
            data = json.load(f)
        items = [str(i) for i in data["items"]]
        if any(".." in i.split("/") or i.startswith("/") for i in items):
            raise ValueError("ready.json 里有不安全的路径")
        new, bak = os.path.join(st, "new"), os.path.join(st, "bak")
        for it in items:
            dst = os.path.join(root, *it.split("/"))
            src = os.path.join(new, *it.split("/"))
            old = os.path.join(bak, *it.split("/"))
            if os.path.exists(dst):
                os.makedirs(os.path.dirname(old), exist_ok=True)
                os.replace(dst, old)
                done.append((old, dst))
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(src, dst)
                done.append((dst, src))
    except Exception as e:
        for a, b in reversed(done):
            try:
                os.replace(a, b)
            except OSError:
                pass
        try:
            os.rmdir(lock)
        except OSError:
            pass
        return None, "%s: %s" % (type(e).__name__, e)
    shutil.rmtree(st, ignore_errors=True)
    return str(data.get("version") or ""), None


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "build":
        r = build(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
        print("CLI patch: %s (%d bytes, runtime %s...)" % (r["patch"]["name"], r["patch"]["size"], r["runtime_hash"][:12]))
    else:
        raise SystemExit("用法：python cli_patch.py build <包目录> <win64|linux-x64> <版本> <输出目录>")
