# -*- coding: utf-8 -*-
"""GitHub Release：本机只传和上一版不同的数据，完整附件由 GitHub Actions（release-assets.yml）用上一版的附件拼出来。

用法（release.ps1 自动运行）：
    python tools/github_release.py start     建 Release（草稿），传变化的数据，触发 Actions
    python tools/github_release.py finish    等 Actions 拼好、核对完，写正文并公开
    python tools/github_release.py assemble <版本> <标记>    在 Actions 里运行
start / finish 可以重复执行：Release 已经公开时只覆盖附件和正文。
"""
import hashlib
import json
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist_installer"
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "deploy")]
from release_prep import artifacts, sha256, version  # noqa: E402

WORKFLOW = "release-assets.yml"


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        raise SystemExit("gh %s 失败：%s" % (" ".join(args[:3]), r.stderr.strip()[:500]))
    return r.stdout.strip() if r.returncode == 0 else None


def _state(ver):
    return DIST / ("github-run-%s.txt" % ver)


def _notes(ver):
    return str(DIST / ("release-notes-%s.md" % ver))


def previous(ver):
    """上一个公开的 Release：(标签, {附件名: (大小, sha256)})；没有返回 ("", {})。"""
    for r in json.loads(gh("release", "list", "--limit", "10", "--json", "tagName,isDraft") or "[]"):
        if not r["isDraft"] and r["tagName"] != "v" + ver:
            assets = json.loads(gh("release", "view", r["tagName"], "--json", "assets"))["assets"]
            return r["tagName"], {a["name"]: (a["size"], (a.get("digest") or "").removeprefix("sha256:")) for a in assets}
    return "", {}


def pack(files, bases, dst):
    """把每个文件相对底稿的变化写进一个包。bases：{文件名: (Release 标签, 底稿路径)}，没有底稿的整个放进去。"""
    from upload_installer import delta
    plan = []
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_STORED) as zf:
        for path in files:
            new = path.read_bytes()
            tag, base = bases.get(path.name, ("", None))
            ops, fresh = delta(new, base.read_bytes()) if base else ([[-1, len(new)]], new)
            zf.writestr(path.name, fresh)
            plan.append({"name": path.name, "sha256": hashlib.sha256(new).hexdigest(), "tag": tag,
                         "base": base.name if base else "", "ops": ops})
        zf.writestr("plan.json", json.dumps(plan))


def unpack(bundle, base_dir, out_dir):
    """按 pack 写的步骤拼出完整文件，SHA256 不对就失败。"""
    out = []
    with zipfile.ZipFile(bundle) as zf:
        for f in json.loads(zf.read("plan.json")):
            old = (base_dir / f["base"]).read_bytes() if f["base"] else b""
            fresh, pos, parts = zf.read(f["name"]), 0, []
            for off, n in f["ops"]:
                if off < 0:
                    parts.append(fresh[pos:pos + n])
                    pos += n
                else:
                    parts.append(old[off:off + n])
            data = b"".join(parts)
            if hashlib.sha256(data).hexdigest() != f["sha256"]:
                raise SystemExit("拼出来的 %s 和发版电脑上的不一致" % f["name"])
            (out_dir / f["name"]).write_bytes(data)
            out.append(out_dir / f["name"])
    return out


def start(ver):
    from upload_installer import pick_base
    if gh("release", "view", "v" + ver, "--json", "isDraft", check=False) is None:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        gh("release", "create", "v" + ver, "--draft", "--target", commit,
           "--title", "Houdini Agent " + ver, "--notes-file", _notes(ver))
    tag, assets = previous(ver)
    files, bases = [DIST / n for n, _d in artifacts(ver)], {}
    for f in files:
        base = pick_base(f.name, str(DIST), {n: size for n, (size, _s) in assets.items()})
        if base and assets[base][1] == sha256(DIST / base):
            bases[f.name] = (tag, DIST / base)
    token = uuid.uuid4().hex[:12]
    bundle = DIST / (token + ".delta")
    try:
        pack(files, bases, bundle)
        print("上传 %.1f MB（完整附件 %.1f MB，%d 个文件以 %s 为底稿）" % (
            bundle.stat().st_size / 1e6, sum(f.stat().st_size for f in files) / 1e6, len(bases), tag or "-"), flush=True)
        gh("release", "upload", "v" + ver, str(bundle))
    finally:
        bundle.unlink(missing_ok=True)
    gh("workflow", "run", WORKFLOW, "-f", "version=" + ver, "-f", "token=" + token)
    _state(ver).write_text(token, encoding="ascii")
    print("已触发 %s（%s）" % (WORKFLOW, token))


def assemble(ver, token):
    work = ROOT / "release-work"
    for d in ("base", "out"):
        (work / d).mkdir(parents=True, exist_ok=True)
    name = token + ".delta"
    gh("release", "download", "v" + ver, "-p", name, "-D", str(work))
    with zipfile.ZipFile(work / name) as zf:
        plan = json.loads(zf.read("plan.json"))
    for tag in {f["tag"] for f in plan if f["base"]}:
        wanted = [x for f in plan if f["tag"] == tag for x in ("-p", f["base"])]
        gh("release", "download", tag, *wanted, "-D", str(work / "base"))
    files = unpack(work / name, work / "base", work / "out")
    gh("release", "upload", "v" + ver, "--clobber", *map(str, files))
    gh("release", "delete-asset", "v" + ver, name, "--yes")
    print("已挂上 %d 个附件" % len(files))


def finish(ver):
    token = _state(ver).read_text(encoding="ascii").strip()
    deadline = time.time() + 35 * 60
    run = None
    while time.time() < deadline:
        runs = json.loads(gh("run", "list", "--workflow", WORKFLOW, "--limit", "20",
                             "--json", "databaseId,displayTitle,status,conclusion,url", check=False) or "[]")
        run = next((r for r in runs if token in r["displayTitle"]), None)
        if run and run["status"] == "completed":
            break
        time.sleep(5)
    else:
        raise SystemExit("等 GitHub Actions 超时：" + (run["url"] if run else "没有找到这次运行"))
    if run["conclusion"] != "success":
        raise SystemExit("GitHub Actions 没有传成功（%s）：%s" % (run["conclusion"], run["url"]))
    gh("release", "edit", "v" + ver, "--draft=false", "--latest",
       "--title", "Houdini Agent " + ver, "--notes-file", _notes(ver))
    _state(ver).unlink()
    print("GitHub Release v%s 已公开" % ver)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["start"], ["finish"]):
        (start if args[0] == "start" else finish)(version())
    elif len(args) == 3 and args[0] == "assemble":
        assemble(args[1], args[2])
    else:
        raise SystemExit(__doc__)
