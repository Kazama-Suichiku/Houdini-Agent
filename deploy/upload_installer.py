#!/usr/bin/env python3
"""
把发版文件上传到网站的 /download/ 目录（独立于网页，部署网页不会清空它）。
用法：
    python deploy/upload_installer.py <本地文件> [服务器上的文件名 ...]     单个文件
    python deploy/upload_installer.py --release <版本>                      一版的全部文件（release.ps1 用）
不给文件名时用本地文件名。给多个文件名时只上传一次，服务器上是同一个文件的多个名字（带版本号的一份 + 固定链接的一份）。

只传变化的部分：本机 dist_installer 和服务器上都有的上一版文件当底稿，按内容切块比对，
服务器用底稿里的旧块 + 这次传的新块拼出新文件，SHA256 对上才替换线上文件；没有底稿或拼出来不对就整个上传。
数据分成几份、用几条连接同时传。
下载地址：https://houdini-agent.com/download/<文件名>
"""
import hashlib
import io
import json
import os
import re
import sys
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor

DLDIR = "/var/www/ha-downloads"
CONNECTIONS = 6
PART = 4 << 20
_VER = re.compile(r"\d+\.\d+\.\d+")

# 在服务器上运行（sudo python3 -）：拼出新文件 → 核对 SHA256 → 换上。参数是 JSON。
_ASSEMBLE = r'''
import hashlib, json, os, shutil, sys
a = json.loads(sys.argv[1])
ops = json.load(open(a["work"] + "/ops.json"))
def fresh():
    for i in range(a["parts"]):
        with open(a["work"] + "/new.%d" % i, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                yield b
src, buf = fresh(), b""
def take(n):
    global buf
    if not buf:
        buf = next(src, b"")
    b, buf = buf[:n], buf[n:]
    return b
old = open(a["base"], "rb") if a["base"] else None
tmp = os.path.join(a["dir"], "." + os.path.basename(a["work"]))
h = hashlib.sha256()
try:
    with open(tmp, "wb") as out:
        for off, n in ops:
            if off >= 0:
                old.seek(off)
            while n:
                b = take(n) if off < 0 else old.read(min(n, 1 << 20))
                if not b:
                    sys.exit("数据不完整")
                h.update(b); out.write(b); n -= len(b)
    if h.hexdigest() != a["sha256"]:
        sys.exit("SHA256 不一致")
    os.chmod(tmp, 0o644)
    shutil.chown(tmp, "www-data", "www-data")
    for name in a["names"]:
        link = tmp + ".link"
        os.link(tmp, link)
        os.replace(link, os.path.join(a["dir"], name))
finally:
    if os.path.exists(tmp):
        os.remove(tmp)
'''


def chunks(data):
    """按内容切块（平均 32 KB）：某处插入 / 删除数据只影响附近的块，后面的块照样对得上。返回 [(摘要, 起点, 长度)]。"""
    import numpy as np
    n = len(data)
    cuts = []
    for off in range(min(8, n)):
        w = np.frombuffer(data, dtype="<u8", offset=off, count=(n - off) // 8)
        cuts.append(np.nonzero((w * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(49) == 0)[0] * 8 + off)
    edges = [0] + [int(x) for x in np.unique(np.concatenate(cuts)) if x] + [n] if n else [0]
    view = memoryview(data)
    return [(hashlib.sha256(view[i:j]).digest(), i, j - i) for i, j in zip(edges, edges[1:])]


def delta(new, old):
    """新文件 = 一串 (旧文件偏移, 长度)，偏移 -1 表示取自新数据。返回 (操作, 新数据)。"""
    have = {}
    for h, i, n in chunks(old):
        have.setdefault(h, i)
    ops, fresh = [], []
    for h, i, n in chunks(new):
        src = have.get(h, -1)
        if src < 0:
            fresh.append(new[i:i + n])
        if ops and (ops[-1][0] < 0 if src < 0 else ops[-1][0] >= 0 and sum(ops[-1]) == src):
            ops[-1][1] += n
        else:
            ops.append([src, n])
    return ops, b"".join(fresh)


def pick_base(name, local_dir, remote_sizes):
    """本机和服务器上都有、大小一致的最近一版同类文件；没有返回空串。"""
    m = _VER.search(name)
    if not m:
        return ""
    pat = re.compile(re.escape(name[:m.start()]) + r"(\d+)\.(\d+)\.(\d+)" + re.escape(name[m.end():]) + "$")
    found = []
    for n in os.listdir(local_dir):
        k = pat.match(n)
        if k and n != name and remote_sizes.get(n) == os.path.getsize(os.path.join(local_dir, n)):
            found.append((tuple(map(int, k.groups())), n))
    return max(found)[1] if found else ""


class Uploader:
    def __init__(self):
        from ssh_conn import connect
        self._connect = connect
        self.main = connect()
        self.sizes = {}
        for line in self.run("find %s -maxdepth 1 -type f -printf '%%s %%f\\n'" % DLDIR).splitlines():
            size, _, name = line.partition(" ")
            self.sizes[name] = int(size)

    def run(self, cmd, stdin=""):
        i, o, e = self.main.exec_command(cmd)
        if stdin:
            i.write(stdin)
        i.channel.shutdown_write()
        out, err = o.read().decode("utf-8", "replace"), e.read().decode("utf-8", "replace")
        if o.channel.recv_exit_status() != 0:
            raise RuntimeError(err.strip() or "命令失败：" + cmd[:80])
        return out

    def _send(self, data, work):
        """切成几 MB 一份，几条连接同时传成 <work>/new.0、new.1……断线的那条重连后接着传剩下的。返回份数。"""
        total = -(-len(data) // PART)
        todo = deque(range(total))

        def worker():
            fails, conn = 0, None
            try:
                while True:
                    try:
                        i = todo.popleft()
                    except IndexError:
                        return
                    try:
                        if conn is None:
                            conn = self._connect()
                            sftp = conn.open_sftp()
                        # putfo 传完会核对服务器上的大小
                        sftp.putfo(io.BytesIO(data[i * PART:(i + 1) * PART]), "%s/new.%d" % (work, i))
                    except Exception:
                        todo.append(i)
                        if conn is not None:
                            conn.close()
                        conn = None
                        fails += 1
                        if fails > 5:
                            raise
                        time.sleep(2 * fails)
            finally:
                if conn is not None:
                    conn.close()

        n = min(CONNECTIONS, total)
        if n:
            with ThreadPoolExecutor(n) as ex:
                for fut in [ex.submit(worker) for _ in range(n)]:
                    fut.result()
        return total

    def upload(self, local, names=()):
        names = list(names) or [os.path.basename(local)]
        with open(local, "rb") as f:
            new = f.read()
        base = pick_base(os.path.basename(local), os.path.dirname(os.path.abspath(local)), self.sizes)
        t = time.time()
        for b in ([base] if base else []) + [""]:
            if b:
                with open(os.path.join(os.path.dirname(os.path.abspath(local)), b), "rb") as f:
                    ops, fresh = delta(new, f.read())
            else:
                ops, fresh = [[-1, len(new)]], new
            work = "/tmp/ha-upload-" + uuid.uuid4().hex[:12]
            try:
                self.run("mkdir " + work)
                parts = self._send(fresh, work)
                with self.main.open_sftp() as s, s.open(work + "/ops.json", "w") as f:
                    f.write(json.dumps(ops))
                arg = json.dumps({"work": work, "parts": parts, "dir": DLDIR, "base": b and DLDIR + "/" + b, "names": names,
                                  "sha256": hashlib.sha256(new).hexdigest()})
                self.run("sudo python3 - '%s'" % arg, _ASSEMBLE)
            except RuntimeError as e:
                if not b:
                    raise
                print("  用 %s 拼接失败（%s），改为整个上传" % (b, e))
                continue
            finally:
                self.run("rm -rf " + work)
            for n in names:
                self.sizes[n] = len(new)
            print("  %s：%.1f MB，实际上传 %.1f MB，%.0f 秒%s" % (
                " + ".join(names), len(new) / 1e6, len(fresh) / 1e6, time.time() - t, "（底稿 %s）" % b if b else ""), flush=True)
            return


def release_files(dist, ver):
    """一版要上传的文件：[(本地路径, [服务器上的文件名])]。命令行包另带 .sha256，一行安装脚本下载后用它校验。"""
    out = [("HoudiniAgent-Setup-%s.exe" % ver, ["HoudiniAgent-Setup.exe"])]
    for ext in ("win64.zip", "linux-x64.tar.gz"):
        name, stable = "HoudiniAgent-CLI-%s-%s" % (ver, ext), "HoudiniAgent-CLI-" + ext
        out.append((name, [stable]))
        with open(os.path.join(dist, name), "rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        with open(os.path.join(dist, name + ".sha256"), "w", encoding="ascii", newline="\n") as f:
            f.write("%s  %s\n" % (digest, stable))
        out.append((name + ".sha256", [stable + ".sha256"]))
        out.append(("HoudiniAgent-CLI-Patch-%s-%s" % (ver, ext), []))
        out.append(("HoudiniAgent-CLI-%s-%s.json" % (ver, ext.split(".")[0]), []))
    out += [("HoudiniAgent-Full-%s.zip" % ver, []), ("HoudiniAgent-Patch-%s.zip" % ver, [])]
    missing = [n for n, _s in out if not os.path.isfile(os.path.join(dist, n))]
    if missing:
        raise SystemExit("dist_installer 下没有：" + "、".join(missing))
    return [(os.path.join(dist, n), [n] + s) for n, s in out]


def main(argv):
    if len(argv) == 2 and argv[0] == "--release":
        dist = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist_installer")
        files = release_files(dist, argv[1])
    elif argv and os.path.isfile(argv[0]):
        files = [(argv[0], argv[1:])]
    else:
        raise SystemExit("用法: python deploy/upload_installer.py <本地文件> [服务器上的文件名 ...] | --release <版本>")
    up = Uploader()
    try:
        for local, names in files:
            up.upload(local, names)
    finally:
        up.main.close()


if __name__ == "__main__":
    main(sys.argv[1:])
