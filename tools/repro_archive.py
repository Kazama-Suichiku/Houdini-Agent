# -*- coding: utf-8 -*-
"""可复现的压缩包：文件内容没变，它在压缩包里的字节就不变。

上传发版文件时只传和上一版不同的数据块（deploy/upload_installer.py）。压缩包里默认记着每次构建的文件时间，
内容一样的文件也会变；这里把时间换成由内容算出来的固定值，并固定文件顺序。
时间跟着内容走而不是取常量：内容变了时间也变，按「时间 + 大小」判断文件是否更新的程序（Python 的 .pyc）不会认错。

用法：
    python repro_archive.py zip <目录> <输出.zip> [包内前缀]
    python repro_archive.py stamp <目录>        把目录里所有文件的修改时间设成固定值（之后用 tar 打包）
"""

import os
import sys
import time
import zipfile
import zlib

_BASE = 1735689600          # 2025-01-01 UTC
_SPAN = 180 * 86400 // 2    # 半年内的偶数秒（zip 的时间精度是 2 秒）


def content_time(path):
    crc = 0
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            crc = zlib.crc32(b, crc)
    return _BASE + crc % _SPAN * 2


def add_file(zf, path, name):
    """按固定时间把一个文件写进 zip。"""
    zi = zipfile.ZipInfo(name.replace("\\", "/"), time.gmtime(content_time(path))[:6])
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.create_system = 0
    zi.external_attr = 0o644 << 16
    with open(path, "rb") as f:
        zf.writestr(zi, f.read(), compresslevel=6)


def walk(root):
    """root 下所有文件的 (完整路径, 相对路径)，顺序固定。"""
    out = []
    for dp, _dns, fns in os.walk(root):
        for fn in fns:
            full = os.path.join(dp, fn)
            out.append((full, os.path.relpath(full, root).replace(os.sep, "/")))
    return sorted(out, key=lambda x: x[1])


def write_zip(files, dst, prefix=""):
    """files：[(完整路径, 包内路径)]。"""
    with zipfile.ZipFile(dst, "w") as zf:
        for full, rel in files:
            add_file(zf, full, prefix + rel)


def stamp(root):
    for dp, dns, fns in os.walk(root, topdown=False):
        for n in fns + dns:
            p = os.path.join(dp, n)
            t = _BASE if os.path.islink(p) or os.path.isdir(p) else content_time(p)
            os.utime(p, (t, t), **({"follow_symlinks": False} if os.path.islink(p) else {}))
    os.utime(root, (_BASE, _BASE))


if __name__ == "__main__":
    if len(sys.argv) in (4, 5) and sys.argv[1] == "zip":
        write_zip(walk(sys.argv[2]), sys.argv[3], sys.argv[4] if len(sys.argv) == 5 else "")
        print("%s (%d bytes)" % (sys.argv[3], os.path.getsize(sys.argv[3])))
    elif len(sys.argv) == 3 and sys.argv[1] == "stamp":
        stamp(sys.argv[2])
    else:
        raise SystemExit(__doc__)
