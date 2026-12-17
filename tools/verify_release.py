# -*- coding: utf-8 -*-
"""发版后核对线上状态和本地产物是否一致：更新清单、下载文件、官网页面、Scoop、GitHub Release、npm。

用法：python tools/verify_release.py          release.ps1 最后自动运行；有一项不对就以非 0 退出
"""
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist_installer"
SITE = "https://houdini-agent.com"
DL = SITE + "/download/"
sys.path.insert(0, str(ROOT / "tools"))
from release_prep import artifacts, sha256, version  # noqa: E402

failures = []
warnings = []


def ok(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        failures.append(what)


def fetch(url, method="GET"):
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(url + ("%st=%d" % (sep, time.time()) if method == "GET" else ""),
                                 method=method, headers={"User-Agent": "ha-verify", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.headers, (r.read() if method == "GET" else b"")


def remote_size(url):
    try:
        h, _ = fetch(url, "HEAD")
        return int(h.get("Content-Length") or -1)
    except Exception:
        return -1


def check_downloads(ver):
    print("下载文件")
    stable = {"HoudiniAgent-Setup-%s.exe" % ver: "HoudiniAgent-Setup.exe",
              "HoudiniAgent-CLI-%s-win64.zip" % ver: "HoudiniAgent-CLI-win64.zip",
              "HoudiniAgent-CLI-%s-linux-x64.tar.gz" % ver: "HoudiniAgent-CLI-linux-x64.tar.gz"}
    for name, _desc in artifacts(ver):
        size = (DIST / name).stat().st_size
        for n in [name] + ([stable[name]] if name in stable else []):
            ok(remote_size(DL + n) == size, "%s 大小 %d" % (n, size))
        if name.startswith("HoudiniAgent-CLI-Patch-"):
            continue
        if name.startswith("HoudiniAgent-CLI-"):
            want = sha256(DIST / name)
            for n in [name] + [stable[name]]:
                _h, body = fetch(DL + n + ".sha256")
                ok(body.decode().split()[0] == want, "%s.sha256" % n)


def check_cli_patches(ver):
    print("命令行版增量补丁")
    for plat in ("win64", "linux-x64"):
        name = "HoudiniAgent-CLI-%s-%s.json" % (ver, plat)
        local = json.loads((DIST / name).read_text(encoding="utf-8"))
        _h, body = fetch(DL + name)
        ok(json.loads(body.decode("utf-8")) == local, name)
        ok(local["patch"]["sha256"] == sha256(DIST / local["patch"]["name"]), "%s 与补丁包一致" % name)


def check_manifest(ver):
    print("更新清单 latest.json")
    _h, body = fetch(DL + "latest.json")
    m = json.loads(body.decode("utf-8"))
    setup = DIST / ("HoudiniAgent-Setup-%s.exe" % ver)
    ok(m.get("version") == ver, "version = %s" % ver)
    ok((m.get("installer") or {}).get("sha256") == sha256(setup), "installer sha256")
    # 3.0.2 及更早的客户端认 app_zip，它们的替换脚本失败时会删坏安装目录：清单里绝不能有
    ok("app_zip" not in m, "没有 app_zip")
    for key, name in (("full_zip", "HoudiniAgent-Full-%s.zip" % ver), ("patch_zip", "HoudiniAgent-Patch-%s.zip" % ver)):
        z = m.get(key) or {}
        ok(z.get("sha256") == sha256(DIST / name), "%s sha256" % key)


def check_site(ver):
    print("官网")
    _h, home = fetch(SITE + "/")
    ok(("<b data-version>%s</b>" % ver) in home.decode("utf-8"), "首页版本号")
    _h, dl = fetch(SITE + "/downloads/")
    ok(re.search(r'\{ver:"%s",[^}]*latest:true' % re.escape(ver), dl.decode("utf-8")) is not None, "下载页最新版")
    _h, notes = fetch(SITE + "/help/release-notes/")
    ok(ver in notes.decode("utf-8"), "帮助站更新日志")
    _h, scoop = fetch(SITE + "/scoop/hagent.json")
    ok(json.loads(scoop.decode("utf-8")).get("version") == ver, "Scoop 清单")


def check_github(ver):
    print("GitHub Release")
    r = subprocess.run(["gh", "release", "view", "v" + ver, "--json", "assets,isDraft"],
                       cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        ok(False, "v%s 存在（%s）" % (ver, r.stderr.strip()[:200]))
        return
    data = json.loads(r.stdout)
    names = {a["name"] for a in data.get("assets") or []}
    want = {n for n, _d in artifacts(ver)}
    ok(not data.get("isDraft"), "已发布（不是草稿）")
    ok(want <= names, "附带 %d 个文件" % len(want))
    ok(not any(n.startswith("HoudiniAgent-App-") for n in names), "没有 HoudiniAgent-App-*（旧客户端会拿它全量替换）")


def check_npm(ver):
    print("npm")
    try:
        _h, body = fetch("https://registry.npmjs.org/houdini-agent")
        vers = json.loads(body.decode("utf-8")).get("versions") or {}
    except Exception as e:
        vers = {}
        warnings.append("npm 查询失败：%s" % e)
    if ver in vers:
        print("  ok    houdini-agent@%s" % ver)
    else:
        # 刚发布的包要几分钟才查得到，不算失败
        warnings.append("npm 上还查不到 houdini-agent@%s（刚发布要等几分钟）" % ver)


def main():
    ver = version()
    print("verify_release: %s" % ver)
    check_manifest(ver)
    check_downloads(ver)
    check_cli_patches(ver)
    check_site(ver)
    check_github(ver)
    check_npm(ver)
    for w in warnings:
        print("  提醒  " + w)
    if failures:
        print("\n%d 项不一致：" % len(failures))
        for f in failures:
            print("  - " + f)
        sys.exit(1)
    print("\n线上状态和本地产物一致。")


if __name__ == "__main__":
    main()
