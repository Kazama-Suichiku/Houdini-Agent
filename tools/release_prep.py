# -*- coding: utf-8 -*-
"""发版前按 VERSION、docs/release_notes.json 和 dist_installer 里的产物，生成所有跟版本有关的文件。

  website/downloads/index.html      下载页 RELEASES 里这一版的条目（日期、大小、SHA-256、徽标、简介），其余版本 latest:false
  website/index.html                首页的版本号
  houdini_agent/ui_web/src/dev/fixture.ts   界面预览数据里的版本号
  README.md / README_CN.md          「版本历史」里这一版的一行
  dist_installer/release-notes-<版本>.md     GitHub Release 正文（含校验和）
  各发布渠道清单                     tools/update_channels.py
  website/help/                     帮助站（更新日志页读 docs/release_notes.json）

docs/release_notes.json 里这一版要有：date、added/improved/fixed（中英）、badge（下载页徽标，英文大写短语）、
summary {zh, en}（一段话：下载页简介、README 版本历史、GitHub Release 开头）。

用法：python tools/release_prep.py          release.ps1 构建后自动调用；重复运行结果相同
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist_installer"
sys.path.insert(0, str(ROOT / "tools"))
import update_channels  # noqa: E402

SECTIONS = (("added", "新增"), ("improved", "改进"), ("fixed", "修复"))


def version():
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def release_entry(ver):
    notes = json.loads((ROOT / "docs" / "release_notes.json").read_text(encoding="utf-8"))
    rel = next((r for r in notes["releases"] if r.get("version") == ver), None)
    if rel is None:
        sys.exit("docs/release_notes.json 里还没有 %s 的更新日志" % ver)
    missing = [k for k in ("date", "badge") if not str(rel.get(k) or "").strip()]
    summ = rel.get("summary") or {}
    missing += ["summary.%s" % k for k in ("zh", "en") if not str(summ.get(k) or "").strip()]
    if missing:
        sys.exit("docs/release_notes.json 里 %s 缺少：%s" % (ver, "、".join(missing)))
    return rel


def artifacts(ver):
    """(文件名, 说明) —— 也是 GitHub Release 要附带的文件，顺序即展示顺序。"""
    return [
        ("HoudiniAgent-Setup-%s.exe" % ver, "安装程序"),
        ("HoudiniAgent-Full-%s.zip" % ver, "全量静默更新包"),
        ("HoudiniAgent-Patch-%s.zip" % ver, "增量补丁更新包"),
        ("HoudiniAgent-CLI-%s-win64.zip" % ver, "命令行版 Windows"),
        ("HoudiniAgent-CLI-%s-linux-x64.tar.gz" % ver, "命令行版 Linux"),
    ]


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def mb(p):
    return "%.1f MB" % (p.stat().st_size / 1048576)


def need(p):
    if not p.is_file():
        sys.exit("缺少产物 %s —— 先构建（build_installer.ps1）" % p)
    return p


CRLF = "\r\n"


def load(p):
    """读成 LF 换行的文本（工作区里可能是 CRLF），写回时按原换行写。"""
    return p.read_text(encoding="utf-8").replace(CRLF, "\n")


def write_if_changed(p, text):
    raw = p.read_text(encoding="utf-8") if p.is_file() else None
    if raw is not None and CRLF in raw:
        text = text.replace("\n", CRLF)
    if raw != text:
        p.write_text(text, encoding="utf-8", newline="")
        print("  wrote", p.relative_to(ROOT))


def js_str(s):
    return json.dumps(str(s), ensure_ascii=False)


def downloads_page(ver, rel, setup):
    p = ROOT / "website" / "downloads" / "index.html"
    s = load(p)
    m = re.search(r"const RELEASES = \[\n", s)
    if not m:
        sys.exit("下载页里找不到 const RELEASES = [")
    s = re.sub(r"latest:true", "latest:false", s)
    major_minor = ".".join(ver.split(".")[:2])
    entry = (
        '  {ver:%s, date:%s, size:%s, latest:true, series:%s, milestone:false, badge:%s,\n'
        '   sha:%s,\n'
        '   zh:%s,\n'
        '   en:%s},\n'
    ) % (js_str(ver), js_str(rel["date"]), js_str(mb(setup)), js_str(major_minor), js_str(rel["badge"]),
         js_str(sha256(setup)), js_str(rel["summary"]["zh"]), js_str(rel["summary"]["en"]))
    # 已有这一版的条目就整条替换（重复运行结果相同）
    old = re.compile(r'  \{ver:"%s",.*?\},\n' % re.escape(ver), re.S)
    if old.search(s):
        s = old.sub(lambda _m: entry, s, count=1)
    else:
        s = s[:m.end()] + entry + s[m.end():]
    write_if_changed(p, s)


def version_markers(ver):
    p = ROOT / "website" / "index.html"
    write_if_changed(p, re.sub(r"(<b data-version>)[^<]*(</b>)", r"\g<1>%s\g<2>" % ver, load(p)))
    p = ROOT / "houdini_agent" / "ui_web" / "src" / "dev" / "fixture.ts"
    write_if_changed(p, re.sub(r'(appVersion:\s*")[^"]*(")', r"\g<1>%s\g<2>" % ver, load(p)))


def readme(ver, rel):
    for name, lang, date_fmt in (("README.md", "en", "*(%s)*"), ("README_CN.md", "zh", "*（%s）*")):
        p = ROOT / name
        s = load(p)
        line = "- **v%s** %s — %s" % (ver, date_fmt % rel["date"], rel["summary"][lang])
        cur = re.compile(r"^- \*\*v%s\*\* .*$" % re.escape(ver), re.M)
        if cur.search(s):
            s = cur.sub(lambda _m: line, s, count=1)
        else:
            first = re.search(r"^- \*\*v\d+(?:\.\d+)+\*\* ", s, re.M)
            if not first:
                sys.exit("%s 里找不到版本历史列表" % name)
            s = s[:first.start()] + line + "\n" + s[first.start():]
        write_if_changed(p, s)


def github_notes(ver, rel):
    out = ["## Houdini Agent %s" % ver, "", rel["summary"]["zh"], ""]
    for key, title in SECTIONS:
        items = [str(it.get("zh") or "") for it in rel.get(key) or []]
        if items:
            out += ["### " + title] + ["- " + it for it in items] + [""]
    out += [
        "### 安装",
        "- 桌面版：下载 `HoudiniAgent-Setup-%s.exe`（自带 `hagent.exe`），或 https://houdini-agent.com/downloads/" % ver,
        "- 命令行版：`curl -fsSL https://houdini-agent.com/install.sh | sh`（Linux）、"
        "`irm https://houdini-agent.com/install.ps1 | iex`（Windows）、`npm install -g houdini-agent`；"
        "已经装了命令行版的，用 `hagent update` 升级",
        "",
        "### 📦 校验（SHA-256）",
    ]
    for name, desc in artifacts(ver):
        p = need(DIST / name)
        out.append("- `%s` (%s, %s): `%s`" % (name, mb(p), desc, sha256(p)))
    write_if_changed(DIST / ("release-notes-%s.md" % ver), "\n".join(out) + "\n")


def main():
    ver = version()
    rel = release_entry(ver)
    print("release_prep: %s" % ver)
    setup = need(DIST / ("HoudiniAgent-Setup-%s.exe" % ver))
    downloads_page(ver, rel, setup)
    version_markers(ver)
    readme(ver, rel)
    github_notes(ver, rel)
    update_channels.main()
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_help_site.py")], cwd=str(ROOT))
    if r.returncode != 0:
        sys.exit("生成帮助站失败")


if __name__ == "__main__":
    main()
