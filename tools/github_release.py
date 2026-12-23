# -*- coding: utf-8 -*-
"""GitHub Release：附件由 GitHub Actions 从官网取（.github/workflows/release-assets.yml），本机不再上传一遍。

用法（release.ps1 自动运行，文件要先传到官网）：
    python tools/github_release.py start     建 Release（草稿）并触发 Actions
    python tools/github_release.py finish    等 Actions 传完，写正文并公开
两步都可以重复执行：Release 已经公开时只覆盖附件和正文。
"""
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist_installer"
sys.path.insert(0, str(ROOT / "tools"))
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


def start(ver):
    if gh("release", "view", "v" + ver, "--json", "isDraft", check=False) is None:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        gh("release", "create", "v" + ver, "--draft", "--target", commit,
           "--title", "Houdini Agent " + ver, "--notes-file", _notes(ver))
    token = uuid.uuid4().hex[:12]
    sums = "\n".join("%s  %s" % (sha256(DIST / n), n) for n, _d in artifacts(ver))
    gh("workflow", "run", WORKFLOW, "-f", "version=" + ver, "-f", "token=" + token, "-f", "sums=" + sums)
    _state(ver).write_text(token, encoding="ascii")
    print("已触发 %s（%s）" % (WORKFLOW, token))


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
    if sys.argv[1:] not in (["start"], ["finish"]):
        raise SystemExit(__doc__)
    (start if sys.argv[1] == "start" else finish)(version())
