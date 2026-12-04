#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 docs/help（topics.json + zh/en Markdown）生成官网帮助中心的静态页面 website/help/。

地址：
  /help/                    中文首页（搜索 + 主题卡片）        /help/en/  英文
  /help/<topic>/            主题页（文章列表）
  /help/<topic>/<article>/  文章页
  /help/release-notes/      更新日志（docs/release_notes.json，与软件里「新功能」对话框同源）
  /help/search-zh.json      站内搜索索引（search-en.json 同理）
  /help/releases.json       最近几个版本的更新内容，官网首页读版本号
  /help/skills.json         内置 Skill 的名称、说明、章节标题和行数（不含正文），官网首页的 Skill 浏览器读这里
软件里的帮助入口（F1、帮助菜单、故障排查、设置里的"了解详情"）都直接打开这些地址。

用法：python tools/build_help_site.py          （生成后用 deploy/remote_deploy.py 的 content 模式同步到服务器）
依赖：python-markdown（只在生成时需要）。
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

import markdown

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "docs" / "help"
OUT = REPO / "website" / "help"
SITE = "https://houdini-agent.com"
LANGS = ("zh", "en")

UI = {
    "zh": {"center": "帮助中心", "home": "主页", "downloads": "历史版本", "download": "下载", "search": "搜索帮助文章…",
           "hero": "搜索答案或按主题浏览", "articles": "篇文章", "prev": "上一篇", "next": "下一篇",
           "results": "条结果", "none": "没有找到相关文章，换个说法试试。",
           "feedback": "没解决你的问题？在 Houdini Agent 里打开 帮助 › 发送反馈…，诊断信息会自动附上。",
           "other": "English", "topics": "主题", "notes": "更新日志", "notes_desc": "每个版本新增、改进和修复了什么。", "added": "新增", "improved": "已改进", "fixed": "已修复", "desc": "Houdini Agent 使用说明：安装、连接 Houdini、模型、场景面板、Meshy、记忆、Skill、故障排查。"},
    "en": {"center": "Help Center", "home": "Home", "downloads": "All versions", "download": "Download", "search": "Search help articles…",
           "hero": "Search for answers or browse by topic", "articles": "articles", "prev": "Previous", "next": "Next",
           "results": "results", "none": "No matching articles. Try other words.",
           "feedback": "Didn't solve your problem? In Houdini Agent, open Help › Send feedback… — diagnostics are attached automatically.",
           "other": "中文", "topics": "Topics", "notes": "Release notes", "notes_desc": "What each version added, improved and fixed.", "added": "New", "improved": "Improved", "fixed": "Fixed", "desc": "Houdini Agent help: install, connect Houdini, models, scene panels, Meshy, memory, skills, troubleshooting."},
}

ICONS = {  # lucide 线条图标（与软件里一致）
    "rocket": '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"/><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M15 2v2M9 2v2M15 20v2M9 20v2M2 15h2M2 9h2M20 15h2M20 9h2"/>',
    "sliders": '<path d="M21 4h-7M10 4H3M21 12h-9M8 12H3M21 20h-5M12 20H3M14 2v4M8 10v4M16 18v4"/>',
    "box": '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5M12 22V12"/>',
    "brain": '<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/>',
    "puzzle": '<path d="M19.439 7.85c-.049.322.059.648.289.878l1.568 1.568c.47.47.706 1.087.706 1.704s-.235 1.233-.706 1.704l-1.611 1.611a.98.98 0 0 1-.837.276c-.47-.07-.802-.48-.968-.925a2.501 2.501 0 1 0-3.214 3.214c.446.166.855.497.925.968a.979.979 0 0 1-.276.837l-1.61 1.61a2.404 2.404 0 0 1-1.705.707 2.402 2.402 0 0 1-1.704-.706l-1.568-1.568a1.026 1.026 0 0 0-.877-.29c-.493.074-.84.504-1.02.968a2.5 2.5 0 1 1-3.237-3.237c.464-.18.894-.527.967-1.02a1.026 1.026 0 0 0-.289-.877l-1.568-1.568A2.402 2.402 0 0 1 1.998 12c0-.617.236-1.234.706-1.704L4.23 8.77c.24-.24.581-.353.917-.303.515.077.877.528 1.073 1.01a2.5 2.5 0 1 0 3.259-3.259c-.482-.196-.933-.558-1.01-1.073-.05-.336.062-.676.303-.917l1.525-1.525A2.402 2.402 0 0 1 12 1.998c.617 0 1.234.236 1.704.706l1.568 1.568c.23.23.556.338.877.29.493-.074.84-.504 1.02-.968a2.5 2.5 0 1 1 3.237 3.237c-.464.18-.894.527-.967 1.02Z"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "wrench": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    "keyboard": '<path d="M10 8h.01M12 12h.01M14 8h.01M16 12h.01M18 8h.01M6 8h.01M7 16h10M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/>',
}


BRAND_SVG = ('<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="11" y="3" width="10" height="7" rx="2.5" fill="currentColor"/>'
             '<rect x="3.5" y="22" width="10" height="7" rx="2.5"/><rect x="18.5" y="22" width="10" height="7" rx="2.5" fill="currentColor"/>'
             '<path d="M16 10v4M8.5 22v-3a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v3"/></svg>')
THEME_SVG = ('<svg class="i-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/></svg><svg class="i-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>')


def icon(name):
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">%s</svg>' % ICONS.get(name, ICONS["message"]))


def esc(s):
    return html.escape(str(s or ""), quote=True)


def load():
    """读源文件：{lang: [topic{id, icon, title, desc, articles:[{id, title, summary, md}]}]}"""
    spec = json.loads((SRC / "topics.json").read_text(encoding="utf-8"))
    data = {}
    for lang in LANGS:
        topics = []
        for t in spec["topics"]:
            arts = []
            for aid in t["articles"]:
                p = SRC / lang / (aid + ".md")
                if not p.is_file():
                    raise SystemExit("missing article: %s" % p)
                text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
                first, _, body = text.partition("\n")
                if not first.startswith("# "):
                    raise SystemExit("article must start with '# Title': %s" % p)
                body = body.lstrip("\n")
                summary = ""
                for para in body.split("\n\n"):
                    para = para.strip()
                    if para and not para.startswith(("#", "|", "-", "1.", "```")):
                        summary = re.sub(r"[`*_>#|]+", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", para)).replace("\n", " ").strip()
                        break
                arts.append({"id": aid, "title": first[2:].strip(), "summary": summary, "md": body})
            topics.append({"id": t["id"], "icon": t.get("icon", ""), "title": t[lang], "desc": t["desc_" + lang], "articles": arts})
        data[lang] = topics
    return data


def base(lang):
    return "/help/" if lang == "zh" else "/help/en/"


def render_md(md_text, lang, where):
    """Markdown → HTML；help:<id> 链接换成站内地址，外链新窗口打开。"""
    def link(m):
        aid = m.group(2)
        if aid not in where:
            raise SystemExit("unknown help link help:%s" % aid)
        return "[%s](%s)" % (m.group(1), base(lang) + where[aid] + "/" + aid + "/")
    md_text = re.sub(r"\[([^\]]*)\]\(help:([^)\s]+)\)", link, md_text)
    out = markdown.markdown(md_text, extensions=["tables", "fenced_code", "sane_lists"], output_format="html5")
    return re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', out)


def page(lang, title, body, nav, alt_path, cur_path, desc=""):
    u = UI[lang]
    other = "en" if lang == "zh" else "zh"
    return f"""<!doctype html>
<html lang="{'zh-CN' if lang == 'zh' else 'en'}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc or u['desc'])}" />
<link rel="canonical" href="{SITE}{cur_path}" />
<link rel="alternate" hreflang="{'en' if lang == 'zh' else 'zh-CN'}" href="{SITE}{alt_path}" />
<meta name="theme-color" content="#faf9f5" />
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml" />
<script>try{{localStorage.setItem('ha_lang','{lang}')}}catch(e){{}}</script>
<script src="/assets/boot.js"></script>
<link rel="stylesheet" href="/assets/site.css" />
<link rel="stylesheet" href="/help/help.css" />
</head>
<body data-lang="{lang}" data-base="{base(lang)}">
<header class="top">
  <div class="top-in">
    <a class="brand" href="/">{BRAND_SVG}Houdini Agent</a><a class="brand hc-center-link" href="{base(lang)}"><span class="hc-sep">/</span><span class="hc-center">{u['center']}</span></a>
    <nav class="nav" id="nav">
      <a href="/">{u['home']}</a><a href="{base(lang)}release-notes/">{u['notes']}</a><a href="/downloads/">{u['downloads']}</a>
    </nav>
    <div class="top-right">
      <a class="lang-btn" href="{alt_path}" hreflang="{other}">{u['other']}</a>
      <button class="icon-btn" data-toggle-theme aria-label="Theme">{THEME_SVG}</button>
      <a class="btn btn-dark btn-sm" data-download href="/download/HoudiniAgent-Setup.exe">{u['download']}</a>
      <button class="icon-btn menu-btn" data-toggle-menu aria-label="Menu"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
    </div>
  </div>
</header>
<div class="hc-body">
  <aside class="hc-nav" aria-label="{u['topics']}">{nav}</aside>
  <main class="hc-main">{body}</main>
</div>
<script src="/assets/site.js"></script>
<script src="/help/help.js" defer></script>
</body>
</html>
"""


def nav_html(lang, topics, cur_topic="", cur_article=""):
    out = []
    notes_link = ('<a class="hc-nav-item%s" href="%srelease-notes/">%s<span>%s</span></a>'
                  % (" is-on" if cur_topic == "release-notes" else "", base(lang), icon("clock"), UI[lang]["notes"]))
    for t in topics:
        on = t["id"] == cur_topic
        out.append('<div class="hc-nav-group%s">' % (" is-open" if on else ""))
        out.append('<a class="hc-nav-item%s" href="%s%s/">%s<span>%s</span></a>'
                   % (" is-on" if on and not cur_article else "", base(lang), t["id"], icon(t["icon"]), esc(t["title"])))
        if on:
            out.append('<div class="hc-nav-sub">')
            for a in t["articles"]:
                out.append('<a class="%s" href="%s%s/%s/">%s</a>' % ("is-on" if a["id"] == cur_article else "", base(lang), t["id"], a["id"], esc(a["title"])))
            out.append("</div>")
        out.append("</div>")
    out.append('<div class="hc-nav-group hc-nav-end">%s</div>' % notes_link)
    return "".join(out)


def search_box(lang, big=False):
    u = UI[lang]
    return ('<form class="hc-search%s" role="search" onsubmit="return false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>'
            '<input type="search" id="hc-q" placeholder="%s" autocomplete="off" aria-label="%s" /></form>'
            '<div id="hc-results" class="hc-results" hidden data-none="%s" data-unit="%s"></div>'
            % (" is-big" if big else "", esc(u["search"]), esc(u["search"]), esc(u["none"]), esc(u["results"])))


def fmt_date(d, lang):
    y, m, day = (int(x) for x in d.split("-"))
    if lang == "zh":
        return "%d年%d月%d日" % (y, m, day)
    return "%s %d, %d" % (("January", "February", "March", "April", "May", "June", "July", "August", "September",
                           "October", "November", "December")[m - 1], day, y)


def release_notes_html(lang):
    """docs/release_notes.json → 更新日志页正文（与软件里「新功能」对话框同源）。"""
    u = UI[lang]
    notes = json.loads((REPO / "docs" / "release_notes.json").read_text(encoding="utf-8"))["releases"]
    out = []
    for r in notes:
        out.append('<section class="rn-ver" id="v%s"><div class="rn-head"><h2>%s</h2><span class="rn-badge">%s</span></div>'
                   % (esc(r["version"]), fmt_date(r["date"], lang), esc(r["version"])))
        for k in ("added", "improved", "fixed"):
            items = [it.get(lang) or it.get("zh") for it in r.get(k) or []]
            if items:
                out.append('<div class="rn-kind">%s</div><ul>%s</ul>' % (u[k], "".join("<li>%s</li>" % esc(x) for x in items)))
        out.append("</section>")
    return "".join(out)


SKILL_DIRS = (REPO / "houdini_agent" / "skills", REPO / "houdini_agent" / "plugins" / "unreal" / "skills")


def skills_excerpt():
    """{name: {desc, toc, lines}}：只公开 description、章节标题和行数，Skill 正文不上官网。"""
    out = {}
    for root in SKILL_DIRS:
        for md in sorted(root.glob("*/SKILL.md")):
            _, fm, body = md.read_text(encoding="utf-8").split("---", 2)
            m = re.search(r"^description:\s*(.+)$", fm, re.M)
            desc = m.group(1).strip().strip("'\"") if m else ""
            lines = body.strip().splitlines()
            toc = [l.rstrip() for l in lines if re.match(r"#{1,3} ", l)][:24]
            refs = md.parent / "references"
            out[md.parent.name] = {"desc": desc, "toc": toc, "lines": len(lines),
                                   "refs": len(list(refs.iterdir())) if refs.is_dir() else 0}
    return out


def build(out_dir=OUT):
    data = load()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    assets = Path(__file__).resolve().parent / "help_site"
    for f in ("help.css", "help.js"):
        shutil.copy2(assets / f, out_dir / f)

    def write(path, text):
        p = out_dir / path.lstrip("/").removeprefix("help/") / "index.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    notes = json.loads((REPO / "docs" / "release_notes.json").read_text(encoding="utf-8"))["releases"]
    (out_dir / "releases.json").write_text(json.dumps(notes[:3], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "skills.json").write_text(json.dumps(skills_excerpt(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    pages = 0
    for lang in LANGS:
        u = UI[lang]
        other = "en" if lang == "zh" else "zh"
        topics = data[lang]
        where = {a["id"]: t["id"] for t in topics for a in t["articles"]}
        crumbs_home = '<a href="%s">%s</a>' % (base(lang), u["center"])

        cards = "".join(
            '<a class="hc-card" href="%s%s/"><span class="hc-card-icon">%s</span><span class="hc-card-title">%s</span>'
            '<span class="hc-card-desc">%s</span><span class="hc-card-count">%d %s</span></a>'
            % (base(lang), t["id"], icon(t["icon"]), esc(t["title"]), esc(t["desc"]), len(t["articles"]), u["articles"])
            for t in topics)
        home = '<div class="hc-home"><h1>%s</h1>%s<div class="hc-grid" id="hc-browse">%s</div></div>' % (u["hero"], search_box(lang, True), cards)
        write(base(lang), page(lang, "%s · Houdini Agent" % u["center"], home, nav_html(lang, topics), base(other), base(lang)))
        pages += 1

        index = []
        for t in topics:
            rows = "".join('<a class="hc-row" href="%s%s/%s/"><span class="hc-row-title">%s</span><span class="hc-row-sub">%s</span></a>'
                           % (base(lang), t["id"], a["id"], esc(a["title"]), esc(a["summary"])) for a in t["articles"])
            body = ('<div class="hc-page"><div class="hc-crumbs">%s</div>%s<h1>%s</h1><p class="hc-lead">%s</p><div class="hc-list">%s</div></div>'
                    % (crumbs_home, search_box(lang), esc(t["title"]), esc(t["desc"]), rows))
            write("%s%s/" % (base(lang), t["id"]),
                  page(lang, "%s · %s" % (t["title"], u["center"]), body, nav_html(lang, topics, t["id"]),
                       "%s%s/" % (base(other), t["id"]), "%s%s/" % (base(lang), t["id"]), t["desc"]))
            pages += 1
            arts = t["articles"]
            for i, a in enumerate(arts):
                pager = '<nav class="hc-pager">'
                pager += ('<a class="hc-pg" href="%s%s/%s/"><span>%s</span>%s</a>' % (base(lang), t["id"], arts[i - 1]["id"], u["prev"], esc(arts[i - 1]["title"]))
                          if i > 0 else "<span></span>")
                pager += ('<a class="hc-pg is-next" href="%s%s/%s/"><span>%s</span>%s</a>' % (base(lang), t["id"], arts[i + 1]["id"], u["next"], esc(arts[i + 1]["title"]))
                          if i < len(arts) - 1 else "<span></span>")
                pager += "</nav>"
                body = ('<article class="hc-page"><div class="hc-crumbs">%s / <a href="%s%s/">%s</a></div>%s<h1>%s</h1>'
                        '<div class="hc-md">%s</div>%s<div class="hc-foot">%s</div></article>'
                        % (crumbs_home, base(lang), t["id"], esc(t["title"]), search_box(lang), esc(a["title"]),
                           render_md(a["md"], lang, where), pager, esc(u["feedback"])))
                path = "%s%s/%s/" % (base(lang), t["id"], a["id"])
                write(path, page(lang, "%s · %s" % (a["title"], u["center"]), body, nav_html(lang, topics, t["id"], a["id"]),
                                 "%s%s/%s/" % (base(other), t["id"], a["id"]), path, a["summary"]))
                pages += 1
                plain = re.sub(r"\s+", " ", re.sub(r"[#*`>|]|\]\([^)]*\)|\[", " ", a["md"])).strip()
                index.append({"t": a["title"], "c": t["title"], "u": path, "s": a["summary"], "x": plain})
        rn_path = "%srelease-notes/" % base(lang)
        body = ('<div class="hc-page"><div class="hc-crumbs">%s</div><h1>%s</h1><p class="hc-lead">%s</p>%s</div>'
                % (crumbs_home, u["notes"], u["notes_desc"], release_notes_html(lang)))
        write(rn_path, page(lang, "%s · Houdini Agent" % u["notes"], body, nav_html(lang, topics, "release-notes"),
                            "%srelease-notes/" % base(other), rn_path, u["notes_desc"]))
        pages += 1
        (out_dir / ("search-%s.json" % lang)).write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return pages


if __name__ == "__main__":
    n = build(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
    print("help site: %d pages → %s" % (n, OUT if len(sys.argv) < 2 else sys.argv[1]))
