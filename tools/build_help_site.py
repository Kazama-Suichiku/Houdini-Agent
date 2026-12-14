#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 docs/help（topics.json + zh/en Markdown）生成官网帮助中心的静态页面 website/help/。

地址：
  /help/                        中文首页（搜索、主题、常见文章）        /help/en/  英文
  /help/<collection>/           主题页（分组的文章列表）
  /help/<collection>/<article>/ 文章页（面包屑、更新日期、本页目录、是否有帮助、相关文章）
  /help/release-notes/          更新日志（docs/release_notes.json，与软件里「新功能」对话框同源）
  /help/search-zh.json          站内搜索索引（search-en.json 同理）
  /help/releases.json           最近几个版本的更新内容，官网首页读版本号
  /help/skills.json             内置 Skill 的名称、说明、章节标题和行数（不含正文），官网首页的 Skill 浏览器读这里
topics.json 的 redirects 里列出搬过家的旧地址，生成跳转页：软件里的帮助入口和官网首页都链着这些地址。

文章源文件格式：
  # 标题
  <!-- related: 文章id, 文章id -->     （可选：文末「相关文章」；不写就取同主题的其他文章）
  第一段是导语（同时用作列表摘要和 meta description）。
  > [!NOTE] / [!TIP] / [!IMPORTANT] / [!WARNING] 开头的引用块渲染成提示框。
  [文字](help:文章id) 链到站内文章。

用法：python tools/build_help_site.py          （生成后用 deploy/remote_deploy.py 的 content 模式同步到服务器）
依赖：python-markdown（只在生成时需要）。
"""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import markdown
from markdown.extensions.toc import slugify_unicode

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "docs" / "help"
OUT = REPO / "website" / "help"
FAVICON_V = "2"  # 换品牌图标时加一，让浏览器重新取 favicon（website/index.html、downloads/index.html 里的 ?v= 同步改）
ASSETS = Path(__file__).resolve().parent / "help_site"
SITE = "https://houdini-agent.com"
LANGS = ("zh", "en")

UI = {
    "zh": {"center": "帮助中心", "home": "主页", "community": "社区", "downloads": "历史版本", "download": "下载", "search": "搜索帮助文章…",
           "hero": "有什么可以帮你？", "hero_sub": "搜索答案，或按主题浏览 Houdini Agent 的使用说明。",
           "popular": "常用：", "collections": "主题", "featured": "常见文章", "articles": "篇文章", "article1": "篇文章",
           "prev": "上一篇", "next": "下一篇", "results": "条结果", "none": "没有找到相关文章，换个说法试试。",
           "searching": "正在搜索…", "updated": "更新于", "on_page": "本页内容", "related": "相关文章",
           "helpful": "这篇文章对你有帮助吗？", "yes": "有帮助", "no": "没有帮助", "thanks": "谢谢你的反馈。",
           "sorry": "抱歉没能帮上忙。在 Houdini Agent 里打开 帮助 › 发送反馈…，写下你遇到的情况，诊断信息会自动附上。",
           "more_help": "还需要帮助？", "more_help_desc": "在 Houdini Agent 里打开 帮助 › 发送反馈…，描述你遇到的问题，诊断信息和最近的日志会自动附上。",
           "trouble_link": "查看故障排查", "browse": "浏览主题", "all_collections": "全部主题",
           "other": "English", "topics": "主题", "notes": "更新日志", "notes_desc": "每个版本新增、改进和修复了什么。",
           "added": "新增", "improved": "已改进", "fixed": "已修复", "copy": "复制", "copied": "已复制",
           "moved": "这篇文章已移到新地址。", "foot_tag": "在 SideFX Houdini 里工作的 AI 助手。",
           "foot_product": "产品", "foot_help": "帮助", "foot_trademark": "SideFX 与 Houdini 是 Side Effects Software Inc. 的商标，本项目与其无关联。",
           "desc": "Houdini Agent 帮助中心：安装、连接 Houdini、模型与账号、命令行版 hagent、Meshy、Unreal、Unity、记忆、Skill、隐私与故障排查。"},
    "en": {"center": "Help Center", "home": "Home", "community": "Community", "downloads": "All versions", "download": "Download", "search": "Search help articles…",
           "hero": "How can we help?", "hero_sub": "Search for answers or browse Houdini Agent guides by topic.",
           "popular": "Popular:", "collections": "Topics", "featured": "Common articles", "articles": "articles", "article1": "article",
           "prev": "Previous", "next": "Next", "results": "results", "none": "No matching articles. Try other words.",
           "searching": "Searching…", "updated": "Updated", "on_page": "On this page", "related": "Related articles",
           "helpful": "Was this article helpful?", "yes": "Yes", "no": "No", "thanks": "Thanks for the feedback.",
           "sorry": "Sorry this didn't help. In Houdini Agent, open Help › Send feedback… and describe what happened — diagnostics are attached automatically.",
           "more_help": "Still need help?", "more_help_desc": "In Houdini Agent, open Help › Send feedback… and describe the problem. Diagnostics and recent logs are attached automatically.",
           "trouble_link": "Go to troubleshooting", "browse": "Browse topics", "all_collections": "All topics",
           "other": "中文", "topics": "Topics", "notes": "Release notes", "notes_desc": "What each version added, improved and fixed.",
           "added": "New", "improved": "Improved", "fixed": "Fixed", "copy": "Copy", "copied": "Copied",
           "moved": "This article has moved.", "foot_tag": "An AI assistant that works inside SideFX Houdini.",
           "foot_product": "Product", "foot_help": "Help", "foot_trademark": "SideFX and Houdini are trademarks of Side Effects Software Inc.; this project is not affiliated with them.",
           "desc": "Houdini Agent Help Center: install, connect Houdini, models and accounts, the hagent command line, Meshy, Unreal, Unity, memory, skills, privacy and troubleshooting."},
}

CALLOUT = {"NOTE": ("说明", "Note", "info"), "TIP": ("提示", "Tip", "bulb"),
           "IMPORTANT": ("重要", "Important", "alert"), "WARNING": ("注意", "Warning", "alert")}

ICONS = {  # lucide 线条图标（与软件里一致）
    "rocket": '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"/><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M15 2v2M9 2v2M15 20v2M9 20v2M2 15h2M2 9h2M20 15h2M20 9h2"/>',
    "terminal": '<path d="m4 17 6-6-6-6"/><path d="M12 19h8"/>',
    "sliders": '<path d="M21 4h-7M10 4H3M21 12h-9M8 12H3M21 20h-5M12 20H3M14 2v4M8 10v4M16 18v4"/>',
    "box": '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5M12 22V12"/>',
    "gamepad": '<path d="M6 12h4M8 10v4M15 13h.01M18 11h.01"/><rect x="2" y="6" width="20" height="12" rx="2"/>',
    "brain": '<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/>',
    "puzzle": '<path d="M19.439 7.85c-.049.322.059.648.289.878l1.568 1.568c.47.47.706 1.087.706 1.704s-.235 1.233-.706 1.704l-1.611 1.611a.98.98 0 0 1-.837.276c-.47-.07-.802-.48-.968-.925a2.501 2.501 0 1 0-3.214 3.214c.446.166.855.497.925.968a.979.979 0 0 1-.276.837l-1.61 1.61a2.404 2.404 0 0 1-1.705.707 2.402 2.402 0 0 1-1.704-.706l-1.568-1.568a1.026 1.026 0 0 0-.877-.29c-.493.074-.84.504-1.02.968a2.5 2.5 0 1 1-3.237-3.237c.464-.18.894-.527.967-1.02a1.026 1.026 0 0 0-.289-.877l-1.568-1.568A2.402 2.402 0 0 1 1.998 12c0-.617.236-1.234.706-1.704L4.23 8.77c.24-.24.581-.353.917-.303.515.077.877.528 1.073 1.01a2.5 2.5 0 1 0 3.259-3.259c-.482-.196-.933-.558-1.01-1.073-.05-.336.062-.676.303-.917l1.525-1.525A2.402 2.402 0 0 1 12 1.998c.617 0 1.234.236 1.704.706l1.568 1.568c.23.23.556.338.877.29.493-.074.84-.504 1.02-.968a2.5 2.5 0 1 1 3.237 3.237c-.464.18-.894.527-.967 1.02Z"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "wrench": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    "keyboard": '<path d="M10 8h.01M12 12h.01M14 8h.01M16 12h.01M18 8h.01M6 8h.01M7 16h10M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    "bulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6M10 22h4"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4M12 17h.01"/>',
    "chev": '<path d="m9 18 6-6-6-6"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4M8 13h8M8 17h5"/>',
    "thumb_up": '<path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
    "thumb_down": '<path d="M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>',
    "menu": '<path d="M4 6h16M4 12h10M4 18h16"/>',
}

# 品牌标志（assets/brand/mark.svg，fill=currentColor）
BRAND_PATHS = ('<path d="M65.64 22.35 A17.00 17.00 0 1 0 49.10 45.98 A14.50 14.50 0 0 1 65.64 22.35Z"/>'
               '<path d="M81.13 56.33 A17.00 17.00 0 1 0 53.55 47.90 A14.50 14.50 0 0 1 81.13 56.33Z"/>'
               '<path d="M53.60 81.57 A17.00 17.00 0 1 0 53.09 52.73 A14.50 14.50 0 0 1 53.60 81.57Z"/>'
               '<path d="M21.09 63.18 A17.00 17.00 0 1 0 48.36 53.78 A14.50 14.50 0 0 1 21.09 63.18Z"/>'
               '<path d="M28.54 26.58 A17.00 17.00 0 1 0 45.90 49.61 A14.50 14.50 0 0 1 28.54 26.58Z"/>')
BRAND_SVG = '<svg viewBox="0 0 100 100" fill="currentColor" aria-hidden="true">%s</svg>' % BRAND_PATHS
THEME_SVG = ('<svg class="i-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/></svg><svg class="i-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>')
SEARCH_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">'
              '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>')


def icon(name, cls=""):
    return ('<svg%s viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">%s</svg>' % (' class="%s"' % cls if cls else "", ICONS.get(name, ICONS["message"])))


def esc(s):
    return html.escape(str(s or ""), quote=True)


# ------------------------------------------------------------------ 读源文件

def _git(*args):
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def updated_dates():
    """{相对路径: 'YYYY-MM-DD'}：有未提交改动的文件用修改时间，否则用最后一次提交的日期。"""
    dirty = {line[3:].strip().strip('"') for line in _git("status", "--porcelain", "--untracked-files=all", "--", "docs/help").splitlines()}
    dates = {}
    cur = None
    for line in _git("log", "--format=@%cs", "--name-only", "--", "docs/help").splitlines():
        if line.startswith("@"):
            cur = line[1:]
        elif line.strip() and cur and line.strip() not in dates:
            dates[line.strip()] = cur
    return dirty, dates


def article_date(p, dirty, dates):
    rel = p.relative_to(REPO).as_posix()
    if rel in dirty or rel not in dates:
        return datetime.date.fromtimestamp(p.stat().st_mtime).isoformat()
    return dates[rel]


def plain(md_text):
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md_text)
    t = re.sub(r"\[!(NOTE|TIP|IMPORTANT|WARNING)\]", "", t)
    t = re.sub(r"(?<!\w)_+|_+(?!\w)", " ", t)   # strip emphasis underscores, keep session_id
    return re.sub(r"\s+", " ", re.sub(r"[`*>#|]+", " ", t)).strip()


def load():
    """{lang: [collection{id, icon, title, desc, sections:[{title, articles:[...]}], articles:[...]}]}"""
    spec = json.loads((SRC / "topics.json").read_text(encoding="utf-8"))
    dirty, dates = updated_dates()
    data = {}
    for lang in LANGS:
        cols = []
        for t in spec["collections"]:
            sections = []
            for sec in t.get("sections") or [{"articles": t["articles"]}]:
                arts = []
                for aid in sec["articles"]:
                    p = SRC / lang / (aid + ".md")
                    if not p.is_file():
                        raise SystemExit("missing article: %s" % p)
                    text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
                    first, _, body = text.partition("\n")
                    if not first.startswith("# "):
                        raise SystemExit("article must start with '# Title': %s" % p)
                    related = []
                    m = re.match(r"\s*<!--\s*related:\s*(.*?)\s*-->\s*\n", body)
                    if m:
                        related = [x.strip() for x in m.group(1).split(",") if x.strip()]
                        body = body[m.end():]
                    body = body.lstrip("\n")
                    summary = ""
                    for para in body.split("\n\n"):
                        para = para.strip()
                        if para and not para.startswith(("#", "|", "-", "1.", "```", ">", "<!--")):
                            summary = plain(para)
                            break
                    arts.append({"id": aid, "title": first[2:].strip(), "summary": summary, "md": body,
                                 "related": related, "date": article_date(p, dirty, dates), "col": t["id"]})
                sections.append({"title": sec.get(lang, ""), "articles": arts})
            cols.append({"id": t["id"], "icon": t.get("icon", ""), "title": t[lang], "desc": t["desc_" + lang],
                         "sections": sections, "articles": [a for s in sections for a in s["articles"]]})
        data[lang] = cols
    return spec, data


def base(lang):
    return "/help/" if lang == "zh" else "/help/en/"


def fmt_date(d, lang):
    y, m, day = (int(x) for x in d.split("-"))
    if lang == "zh":
        return "%d年%d月%d日" % (y, m, day)
    return "%s %d, %d" % (("January", "February", "March", "April", "May", "June", "July", "August", "September",
                           "October", "November", "December")[m - 1], day, y)


# ------------------------------------------------------------------ Markdown

def render_md(md_text, lang, where):
    """Markdown → (HTML, [(id, h2 文字)])；help:<id> 换成站内地址，外链新窗口打开，[!NOTE] 引用块变提示框。"""
    def link(m):
        aid, frag = m.group(2), m.group(3) or ""
        if aid not in where:
            raise SystemExit("unknown help link help:%s" % aid)
        return "[%s](%s%s)" % (m.group(1), base(lang) + where[aid] + "/" + aid + "/", frag)
    md_text = re.sub(r"\[([^\]]*)\]\(help:([a-z0-9-]+)(#[^)\s]*)?\)", link, md_text)
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"], output_format="html5", lazy_ol=False,
                           extension_configs={"toc": {"slugify": slugify_unicode, "toc_depth": "2-3"}})
    out = md.convert(md_text)
    out = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', out)

    def callout(m):
        kind = m.group(1)
        zh, en, ic = CALLOUT[kind]
        inner = m.group(2).strip()
        inner = re.sub(r"^<p>\s*</p>", "", inner).strip()
        if not inner.startswith("<"):
            inner = "<p>" + inner
        return ('<div class="hc-callout is-%s"><div class="hc-callout-t">%s%s</div>%s</div>'
                % (kind.lower(), icon(ic), zh if lang == "zh" else en, inner))
    out = re.sub(r"<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING)\]\s*(.*?)</blockquote>", callout, out, flags=re.S)
    # 编号步骤：给顶层有序列表加样式类
    out = out.replace("<ol>", '<ol class="hc-steps">')
    # 被代码块隔开的步骤（「2.」接着「1.」后面）从原编号继续数
    out = re.sub(r'<ol start="(\d+)">', lambda m: '<ol class="hc-steps" start="%s" style="counter-reset:step %d">'
                 % (m.group(1), int(m.group(1)) - 1), out)
    heads = [(t["id"], html.unescape(re.sub("<[^>]+>", "", t["name"]))) for t in md.toc_tokens if t["level"] == 2]
    return out, heads


# ------------------------------------------------------------------ 版面

def search_box(lang, kind):
    """kind: hero（首页大搜索框，结果就地显示）/ top（顶栏，下拉结果）/ inline（窄屏页内）"""
    u = UI[lang]
    return ('<div class="hc-search-wrap is-%s" data-hc-search><form class="hc-search" role="search" onsubmit="return false">%s'
            '<input type="search"%s placeholder="%s" autocomplete="off" aria-label="%s" /><kbd class="hc-kbd">/</kbd></form>'
            '<div class="hc-results" hidden data-none="%s" data-unit="%s" data-searching="%s"></div></div>'
            # 顶栏的搜索框 size=1：最小宽度不再按 20 个字符算，窄屏时让出位置给导航，不把顶栏撑出横向滚动
            % (kind, SEARCH_SVG, ' size="1"' if kind == "top" else "", esc(u["search"]), esc(u["search"]), esc(u["none"]), esc(u["results"]), esc(u["searching"])))


def page(lang, title, body, nav, alt_path, cur_path, desc="", top_search=True, toc=""):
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
<link rel="alternate" hreflang="{'zh-CN' if lang == 'zh' else 'en'}" href="{SITE}{cur_path}" />
<link rel="alternate" hreflang="{'en' if lang == 'zh' else 'zh-CN'}" href="{SITE}{alt_path}" />
<meta property="og:title" content="{esc(title)}" />
<meta property="og:description" content="{esc(desc or u['desc'])}" />
<meta name="theme-color" content="#faf9f5" />
<link rel="icon" href="/assets/favicon.svg?v={FAVICON_V}" type="image/svg+xml" />
<link rel="icon" href="/favicon.ico" sizes="any" />
<link rel="icon" href="/assets/favicon-192.png" type="image/png" sizes="192x192" />
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png" />
<script>try{{localStorage.setItem('ha_lang','{lang}')}}catch(e){{}}</script>
<script src="/assets/boot.js"></script>
<link rel="stylesheet" href="/assets/site.css" />
<link rel="stylesheet" href="/help/help.css" />
</head>
<body class="hc" data-lang="{lang}" data-base="{base(lang)}">
<header class="top">
  <div class="top-in">
    <a class="brand" href="/" aria-label="Houdini Agent">{BRAND_SVG}<span class="hc-brand-name">Houdini Agent</span></a><a class="hc-center-link" href="{base(lang)}"><span class="hc-sep">/</span>{u['center']}</a>
    {search_box(lang, 'top') if top_search else ''}
    <nav class="nav" id="nav">
      <a href="/">{u['home']}</a><a href="/community/">{u['community']}</a><a href="{base(lang)}release-notes/">{u['notes']}</a><a href="/downloads/">{u['downloads']}</a>
    </nav>
    <div class="top-right">
      <a class="lang-btn" href="{alt_path}" hreflang="{other}">{u['other']}</a>
      <button class="icon-btn" data-toggle-theme aria-label="Theme">{THEME_SVG}</button>
      <a class="btn btn-dark btn-sm" data-download href="/download/HoudiniAgent-Setup.exe">{u['download']}</a>
      <button class="icon-btn menu-btn" data-toggle-menu aria-label="Menu"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
    </div>
  </div>
</header>
<div class="hc-body{' has-toc' if toc else ''}">
  <aside class="hc-nav" id="hc-nav" aria-label="{u['topics']}">{nav}</aside>
  <div class="hc-scrim" data-hc-close></div>
  <main class="hc-main">{body}</main>
  {toc}
</div>
{footer(lang)}
<script src="/assets/site.js"></script>
<script src="/help/help.js" defer></script>
</body>
</html>
"""


def footer(lang):
    u = UI[lang]
    b = base(lang)
    return (f'<footer class="hc-footer"><div class="hc-footer-in">'
            f'<div class="hc-foot-brand"><a class="brand" href="/">{BRAND_SVG}Houdini Agent</a><p>{u["foot_tag"]}</p></div>'
            f'<div><h4>{u["foot_product"]}</h4><ul><li><a data-download href="/download/HoudiniAgent-Setup.exe">{u["download"]}</a></li>'
            f'<li><a href="/downloads/">{u["downloads"]}</a></li><li><a href="/community/">{u["community"]}</a></li><li><a href="{b}release-notes/">{u["notes"]}</a></li></ul></div>'
            f'<div><h4>{u["foot_help"]}</h4><ul><li><a href="{b}">{u["center"]}</a></li><li><a href="{b}start/install-launch/">'
            f'{"安装 Houdini Agent" if lang == "zh" else "Install Houdini Agent"}</a></li><li><a href="{b}trouble/">'
            f'{"故障排查" if lang == "zh" else "Troubleshooting"}</a></li><li><a href="{b}privacy/">{"隐私与数据" if lang == "zh" else "Privacy & data"}</a></li></ul></div>'
            f'<div><h4>{"法律" if lang == "zh" else "Legal"}</h4><ul><li><a href="/community/terms.html">{"服务条款" if lang == "zh" else "Terms"}</a></li>'
            f'<li><a href="/community/privacy.html">{"隐私政策" if lang == "zh" else "Privacy policy"}</a></li><li><a href="/community/refund.html">{"退款政策" if lang == "zh" else "Refunds"}</a></li>'
            f'<li><a href="mailto:support@dylven.com">{"联系我们" if lang == "zh" else "Contact"}</a></li></ul></div>'
            f'<div class="hc-foot-legal"><span>© {datetime.date.today().year} Houdini Agent · MIT License</span><span>{u["foot_trademark"]}</span></div>'
            f'</div></footer>')


def nav_html(lang, cols, cur_col="", cur_article=""):
    u = UI[lang]
    out = ['<a class="hc-nav-home%s" href="%s">%s</a>' % (" is-on" if not cur_col else "", base(lang), u["all_collections"])]
    for t in cols:
        on = t["id"] == cur_col
        out.append('<div class="hc-nav-group%s">' % (" is-open" if on else ""))
        out.append('<a class="hc-nav-item%s" href="%s%s/">%s<span>%s</span><em>%d</em></a>'
                   % (" is-on" if on and not cur_article else "", base(lang), t["id"], icon(t["icon"]), esc(t["title"]), len(t["articles"])))
        if on:
            out.append('<div class="hc-nav-sub">')
            for a in t["articles"]:
                out.append('<a class="%s" href="%s%s/%s/">%s</a>' % ("is-on" if a["id"] == cur_article else "", base(lang), t["id"], a["id"], esc(a["title"])))
            out.append("</div>")
        out.append("</div>")
    out.append('<div class="hc-nav-group hc-nav-end"><a class="hc-nav-item%s" href="%srelease-notes/">%s<span>%s</span></a></div>'
               % (" is-on" if cur_col == "release-notes" else "", base(lang), icon("clock"), u["notes"]))
    return "".join(out)


def crumbs(lang, *items):
    u = UI[lang]
    parts = ['<a href="%s">%s</a>' % (base(lang), u["center"])]
    for href, text in items:
        parts.append('<a href="%s">%s</a>' % (href, esc(text)) if href else "<span>%s</span>" % esc(text))
    return '<nav class="hc-crumbs" aria-label="breadcrumb">%s</nav>' % ('<i>›</i>'.join(parts))


def browse_btn(lang):
    return ('<button class="hc-browse-btn" data-hc-open>%s%s</button>' % (icon("menu"), UI[lang]["browse"]))


def row(lang, a, col_id):
    return ('<a class="hc-row" href="%s%s/%s/">%s<span class="hc-row-text"><span class="hc-row-title">%s</span>'
            '<span class="hc-row-sub">%s</span></span>%s</a>'
            % (base(lang), col_id, a["id"], icon("file", "hc-row-ic"), esc(a["title"]), esc(a["summary"]), icon("chev", "hc-row-go")))


def count_label(lang, n):
    u = UI[lang]
    return "%d %s" % (n, u["article1"] if n == 1 else u["articles"])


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


SKILL_DIRS = tuple(REPO / "houdini_agent" / "plugins" / p / "skills" for p in ("core", "houdini", "unreal", "unity"))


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


def redirect_page(target, lang):
    return ('<!doctype html><html lang="%s"><head><meta charset="utf-8" /><title>%s</title>'
            '<meta name="robots" content="noindex" /><link rel="canonical" href="%s%s" />'
            '<meta http-equiv="refresh" content="0; url=%s" />'
            '<script>location.replace("%s"+location.search+location.hash)</script></head>'
            '<body><p>%s <a href="%s">%s%s</a></p></body></html>\n'
            % ("zh-CN" if lang == "zh" else "en", esc(UI[lang]["moved"]), SITE, target, target, target,
               esc(UI[lang]["moved"]), target, SITE, target))


# ------------------------------------------------------------------ 生成

def build(out_dir=OUT):
    spec, data = load()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for f in ("help.css", "help.js"):
        shutil.copy2(ASSETS / f, out_dir / f)

    indexed = []

    def write(path, text):
        p = out_dir / path.lstrip("/").removeprefix("help/") / "index.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        if 'content="noindex"' not in text:
            indexed.append(path)

    notes = json.loads((REPO / "docs" / "release_notes.json").read_text(encoding="utf-8"))["releases"]
    (out_dir / "releases.json").write_text(json.dumps(notes[:3], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "skills.json").write_text(json.dumps(skills_excerpt(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    pages = 0
    for lang in LANGS:
        u = UI[lang]
        other = "en" if lang == "zh" else "zh"
        cols = data[lang]
        where = {a["id"]: t["id"] for t in cols for a in t["articles"]}
        by_id = {a["id"]: a for t in cols for a in t["articles"]}
        col_by_id = {t["id"]: t for t in cols}

        # ---- 首页
        cards = "".join(
            '<a class="hc-card" href="%s%s/"><span class="hc-card-icon">%s</span><span class="hc-card-title">%s</span>'
            '<span class="hc-card-desc">%s</span><span class="hc-card-count">%s</span></a>'
            % (base(lang), t["id"], icon(t["icon"]), esc(t["title"]), esc(t["desc"]), count_label(lang, len(t["articles"])))
            for t in cols)
        chips = "".join('<a href="%s%s/%s/">%s</a>' % (base(lang), where[aid], aid, esc(by_id[aid]["title"]))
                        for aid in spec.get("popular", []))
        featured = "".join(row(lang, by_id[aid], where[aid]) for aid in spec.get("featured", []))
        home = ('<div class="hc-home"><section class="hc-hero"><h1>%s</h1><p>%s</p>%s<div class="hc-chips"><span>%s</span>%s</div></section>'
                '<div id="hc-browse"><h2 class="hc-h2">%s</h2><div class="hc-grid">%s</div>'
                '<h2 class="hc-h2">%s</h2><div class="hc-list">%s</div>%s</div></div>'
                % (u["hero"], u["hero_sub"], search_box(lang, "hero"), u["popular"], chips, u["collections"], cards,
                   u["featured"], featured, more_help(lang)))
        write(base(lang), page(lang, "%s · Houdini Agent" % u["center"], home, nav_html(lang, cols), base(other), base(lang),
                               top_search=False))
        pages += 1

        index = []
        for t in cols:
            secs = []
            for s in t["sections"]:
                head = '<h2 class="hc-sec-title">%s</h2>' % esc(s["title"]) if s["title"] else ""
                secs.append('<section class="hc-sec">%s<div class="hc-list">%s</div></section>'
                            % (head, "".join(row(lang, a, t["id"]) for a in s["articles"])))
            body = ('<div class="hc-page">%s%s%s<header class="hc-col-head"><span class="hc-col-icon">%s</span><div><h1>%s</h1>'
                    '<p class="hc-lead">%s</p><span class="hc-col-count">%s</span></div></header>%s%s</div>'
                    % (browse_btn(lang), search_box(lang, "inline"), crumbs(lang, (None, t["title"])), icon(t["icon"]), esc(t["title"]),
                       esc(t["desc"]), count_label(lang, len(t["articles"])), "".join(secs), more_help(lang)))
            write("%s%s/" % (base(lang), t["id"]),
                  page(lang, "%s · %s" % (t["title"], u["center"]), body, nav_html(lang, cols, t["id"]),
                       "%s%s/" % (base(other), t["id"]), "%s%s/" % (base(lang), t["id"]), t["desc"]))
            pages += 1

            arts = t["articles"]
            for i, a in enumerate(arts):
                html_body, heads = render_md(a["md"], lang, where)
                pager = '<nav class="hc-pager">'
                pager += ('<a class="hc-pg" href="%s%s/%s/"><span>%s</span>%s</a>' % (base(lang), t["id"], arts[i - 1]["id"], u["prev"], esc(arts[i - 1]["title"]))
                          if i > 0 else "<span></span>")
                pager += ('<a class="hc-pg is-next" href="%s%s/%s/"><span>%s</span>%s</a>' % (base(lang), t["id"], arts[i + 1]["id"], u["next"], esc(arts[i + 1]["title"]))
                          if i < len(arts) - 1 else "<span></span>")
                pager += "</nav>"
                rel_ids = a["related"] or [x["id"] for x in arts if x["id"] != a["id"]][:4]
                for rid in rel_ids:
                    if rid not in by_id:
                        raise SystemExit("unknown related article %s in %s" % (rid, a["id"]))
                related = ('<section class="hc-related"><h2>%s</h2><ul>%s</ul></section>'
                           % (u["related"], "".join('<li><a href="%s%s/%s/">%s<span>%s</span></a></li>'
                                                    % (base(lang), where[r], r, icon("file"), esc(by_id[r]["title"])) for r in rel_ids)))
                feedback = ('<div class="hc-helpful" data-hc-helpful><span class="hc-helpful-q">%s</span>'
                            '<button data-v="yes">%s%s</button><button data-v="no">%s%s</button>'
                            '<p class="hc-helpful-a" data-yes="%s" data-no="%s" hidden></p></div>'
                            % (u["helpful"], icon("thumb_up"), u["yes"], icon("thumb_down"), u["no"], esc(u["thanks"]), esc(u["sorry"])))
                toc = ""
                if len(heads) >= 2:
                    toc = ('<aside class="hc-toc" aria-label="%s"><div class="hc-toc-t">%s</div>%s</aside>'
                           % (u["on_page"], u["on_page"], "".join('<a href="#%s">%s</a>' % (esc(h), esc(tx)) for h, tx in heads)))
                body = ('<article class="hc-page hc-article">%s%s%s<h1>%s</h1><div class="hc-meta">%s<span>%s %s</span></div>'
                        '<div class="hc-md">%s</div>%s%s%s</article>'
                        % (browse_btn(lang), search_box(lang, "inline"), crumbs(lang, ("%s%s/" % (base(lang), t["id"]), t["title"])),
                           esc(a["title"]), '<a class="hc-meta-col" href="%s%s/">%s%s</a>' % (base(lang), t["id"], icon(t["icon"]), esc(t["title"])),
                           u["updated"], fmt_date(a["date"], lang), html_body, feedback, related, pager))
                path = "%s%s/%s/" % (base(lang), t["id"], a["id"])
                write(path, page(lang, "%s · %s" % (a["title"], u["center"]), body, nav_html(lang, cols, t["id"], a["id"]),
                                 "%s%s/%s/" % (base(other), t["id"], a["id"]), path, a["summary"], toc=toc))
                pages += 1
                index.append({"t": a["title"], "c": t["title"], "u": path, "s": a["summary"],
                              "h": " · ".join(tx for _, tx in heads), "x": plain(a["md"])})

        rn_path = "%srelease-notes/" % base(lang)
        body = ('<div class="hc-page">%s%s<h1>%s</h1><p class="hc-lead">%s</p>%s</div>'
                % (browse_btn(lang), crumbs(lang, (None, u["notes"])), u["notes"], u["notes_desc"], release_notes_html(lang)))
        write(rn_path, page(lang, "%s · Houdini Agent" % u["notes"], body, nav_html(lang, cols, "release-notes"),
                            "%srelease-notes/" % base(other), rn_path, u["notes_desc"]))
        pages += 1

        for old, new in spec.get("redirects", {}).items():
            if new.endswith("/"):
                if new.rstrip("/") not in col_by_id:
                    raise SystemExit("redirect to unknown collection: %s" % new)
                target = base(lang) + new
            else:
                if new not in where:
                    raise SystemExit("redirect to unknown article: %s" % new)
                target = "%s%s/%s/" % (base(lang), where[new], new)
            if (out_dir / (base(lang) + old).removeprefix("/help/") / "index.html").exists():
                raise SystemExit("redirect would overwrite a real page: %s" % old)
            write(base(lang) + old, redirect_page(target, lang))
        (out_dir / ("search-%s.json" % lang)).write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pages_html = list(out_dir.rglob("index.html"))
    if out_dir == OUT:
        write_sitemap(indexed)
        pages_html += [REPO / "website" / "index.html", REPO / "website" / "downloads" / "index.html"]
        pages_html += sorted((REPO / "website" / "community").glob("*.html"))
    stamp_assets(pages_html, out_dir)
    return pages


_ASSET_REF = re.compile(r'"(/assets/[\w.-]+\.(?:css|js)|/help/help\.(?:css|js)|/community/(?:community\.(?:css|js)|account\.css))(?:\?v=[0-9a-f]+)?"')


def stamp_assets(pages, help_dir):
    """给页面里 /assets/*.css|js、/help/help.css|js 、/community/community.css|js 和 /community/account.css 的引用加上内容哈希（?v=…）。
    nginx 给静态资源 30 天缓存：地址不变时，改过样式后浏览器还拿旧 CSS 配新页面，版面直接散掉。"""
    ver = {}

    def stamp(m):
        ref = m.group(1)
        if ref not in ver:
            f = (help_dir / ref[len("/help/"):]) if ref.startswith("/help/") else (REPO / "website" / ref.lstrip("/"))
            ver[ref] = hashlib.sha256(f.read_bytes()).hexdigest()[:10] if f.exists() else ""
        return '"%s%s"' % (ref, "?v=" + ver[ref] if ver[ref] else "")
    for page in pages:
        text = page.read_text(encoding="utf-8")
        new = _ASSET_REF.sub(stamp, text)
        if new != text:
            page.write_text(new, encoding="utf-8", newline="")


def write_sitemap(help_paths):
    """website/sitemap.xml：首页、下载页、社区列表页和帮助中心的全部正式页面（跳转页不收录），robots.txt 指向它。"""
    urls = ["/", "/downloads/", "/community/"] + sorted(set(help_paths))
    body = "".join("  <url><loc>%s%s</loc></url>\n" % (SITE, esc(u)) for u in urls)
    (REPO / "website" / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n' % body,
        encoding="utf-8")


def more_help(lang):
    u = UI[lang]
    return ('<section class="hc-more"><div><h2>%s</h2><p>%s</p></div><a class="btn btn-sm hc-more-btn" href="%strouble/">%s</a></section>'
            % (u["more_help"], u["more_help_desc"], base(lang), u["trouble_link"]))


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    n = build(target)
    print("help site: %d pages → %s" % (n, target))
