# -*- coding: utf-8 -*-
"""社区作品草稿与作品包。

草稿目录：<用户数据>/community/drafts/<slug>/
    site/index.html   介绍页（Agent 按 community-publish skill 的模板写）
    site/**           页面用到的图片、视频、css、js（相对路径引用）
    site/cover.*      可选封面（png / jpg / webp）
    files/*           要附带下载的工程文件（也可以在发布时指定草稿外的文件）

作品包 zip：site/** + files/<basename>，限制见 API.md，打包前在本地先校验一遍，给出中文错误。
"""

from __future__ import annotations

import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from houdini_agent.utils.app_dirs import data_root

MB = 1024 * 1024
MAX_ZIP = 300 * MB
MAX_SITE_BYTES = 150 * MB
MAX_SITE_FILES = 500
MAX_FILE_BYTES = 200 * MB
MAX_FILES = 10
MAX_TITLE = 80
MAX_SUMMARY = 140
MAX_TAGS = 6
APPS = ("houdini", "unreal", "other")
COVER_NAMES = ("cover.png", "cover.jpg", "cover.jpeg", "cover.webp")

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_TAG_RE = re.compile(r"^[a-z0-9-]{1,32}$")
# 已经压缩过的格式直接存储，不再 deflate
_STORED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov", ".zip", ".7z",
               ".gz", ".hiplc", ".hipnc", ".woff", ".woff2", ".glb", ".usdz"}
_TEXT_EXT = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg", ".txt", ".md"}
_BLOCKED_FILE_EXT = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".msi", ".scr", ".com", ".vbs", ".sh"}

# 页面里不能出现的东西（本机路径、密钥）
_LOCAL_REF_RE = re.compile(r"""(?:src|href|poster|data)\s*=\s*["']\s*(file:|[A-Za-z]:[\\/]|\\\\|/Users/|/home/)""", re.I)
_LOCAL_URL_RE = re.compile(r"""url\(\s*["']?\s*(file:|[A-Za-z]:[\\/])""", re.I)
_SECRET_RES = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "疑似 API Key（sk-…）"),
    (re.compile(r"\bmsy_[A-Za-z0-9]{16,}"), "疑似 Meshy API Key（msy_…）"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"), "疑似 GitHub token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "疑似 AWS Access Key"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{24,}"), "疑似登录凭证（Bearer token）"),
)
_REF_RE = re.compile(r"""(?:src|href|poster)\s*=\s*["']([^"'#?]+)""", re.I)


class BundleError(Exception):
    """草稿 / 元数据不符合要求（message 是给用户和 Agent 看的中文说明）。"""


def drafts_root() -> Path:
    return data_root() / "community" / "drafts"


def work_dir() -> Path:
    d = data_root() / "community" / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def check_slug(slug: str) -> str:
    s = str(slug or "").strip().lower()
    if not _SLUG_RE.match(s):
        raise BundleError("草稿名只能用小写字母、数字、- 和 _（1–64 个字符，字母或数字开头），例如 stone-wall-generator")
    return s


def draft_dir(slug_or_path: str) -> Path:
    """草稿名 → 草稿目录；也接受草稿目录的完整路径（必须在 drafts 目录下）。"""
    raw = str(slug_or_path or "").strip()
    if not raw:
        raise BundleError("缺少草稿名（draft）")
    root = drafts_root().resolve()
    if any(c in raw for c in "/\\:"):
        p = Path(raw).expanduser().resolve()
        if p.name == "site":
            p = p.parent
        try:
            p.relative_to(root)
        except ValueError:
            raise BundleError("草稿必须放在 %s 下（先用 community_create_draft 建草稿）" % root)
        return p
    return root / check_slug(raw)


def fmt_size(n: int) -> str:
    if n >= MB:
        return "%.1f MB" % (n / MB)
    if n >= 1024:
        return "%.0f KB" % (n / 1024)
    return "%d B" % n


# ---------------- 元数据 ----------------

def normalize_tags(tags: Any) -> List[str]:
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,，\s]+", tags) if t]
    out: List[str] = []
    for t in tags or []:
        s = re.sub(r"\s+", "-", str(t).strip().lower()).strip("-")
        if not s:
            continue
        if not _TAG_RE.match(s):
            raise BundleError("标签「%s」不合规：只能用小写英文字母、数字和 -（例如 terrain、hda、procedural）" % t)
        if s not in out:
            out.append(s)
    if len(out) > MAX_TAGS:
        raise BundleError("标签最多 %d 个（现在 %d 个）" % (MAX_TAGS, len(out)))
    return out


def check_meta(title: str, summary: str = "", tags: Any = None, app: str = "") -> Dict[str, Any]:
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    if not title:
        raise BundleError("缺少标题（title）")
    if len(title) > MAX_TITLE:
        raise BundleError("标题最多 %d 个字（现在 %d 个）" % (MAX_TITLE, len(title)))
    summary = re.sub(r"\s+", " ", str(summary or "")).strip()
    if len(summary) > MAX_SUMMARY:
        raise BundleError("一句话介绍最多 %d 个字（现在 %d 个）" % (MAX_SUMMARY, len(summary)))
    app = str(app or "houdini").strip().lower()
    if app not in APPS:
        raise BundleError("app 只能是 houdini / unreal / other")
    return {"title": title, "summary": summary, "tags": normalize_tags(tags), "app": app}


# ---------------- 草稿扫描 ----------------

def _iter_site(site: Path) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(site, followlinks=False):
        d = Path(dirpath)
        for dn in list(dirnames):
            if (d / dn).is_symlink():
                raise BundleError("site/ 里不能有链接：%s" % (d / dn).relative_to(site).as_posix())
        for fn in filenames:
            p = d / fn
            if p.is_symlink():
                raise BundleError("site/ 里不能有链接：%s" % p.relative_to(site).as_posix())
            yield p


def _resolve_files(draft: Path, files: Optional[List[str]]) -> List[Path]:
    """要附带的工程文件：草稿 files/ 里的全部 + 参数里点名的（绝对路径，或相对草稿 files/ 的名字）。"""
    out: List[Path] = []
    fdir = draft / "files"
    if fdir.is_dir():
        for p in sorted(fdir.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                out.append(p)
    for f in files or []:
        s = str(f or "").strip()
        if not s:
            continue
        p = Path(s).expanduser()
        if not p.is_absolute():
            p = fdir / s
        if p.is_symlink():
            raise BundleError("附带文件不能是链接：%s" % s)
        if p.is_dir():
            raise BundleError("附带文件不能是文件夹：%s（请先打成 .zip）" % s)
        if not p.is_file():
            raise BundleError("附带文件不存在：%s" % s)
        if all(p.resolve() != q.resolve() for q in out):
            out.append(p)
    return out


def scan_draft(draft: Path, files: Optional[List[str]] = None) -> Dict[str, Any]:
    """校验草稿（site/ + 附带文件）是否符合作品包限制。返回摘要；不合规抛 BundleError。"""
    draft = Path(draft)
    site = draft / "site"
    index = site / "index.html"
    if not index.is_file():
        raise BundleError("草稿里没有 site/index.html：%s（先用 community_create_draft 建草稿并写好介绍页）" % index)
    site_files, site_bytes = [], 0
    for p in _iter_site(site):
        if p.name.startswith(".") or p.name in ("Thumbs.db", "desktop.ini"):
            continue
        site_files.append(p)
        site_bytes += p.stat().st_size
    if len(site_files) > MAX_SITE_FILES:
        raise BundleError("site/ 最多 %d 个文件（现在 %d 个）" % (MAX_SITE_FILES, len(site_files)))
    if site_bytes > MAX_SITE_BYTES:
        raise BundleError("site/ 合计不能超过 150 MB（现在 %s）：视频请压缩或降低分辨率" % fmt_size(site_bytes))

    errors, warnings = [], []
    rel_set = {p.relative_to(site).as_posix().lower() for p in site_files}
    for p in site_files:
        if p.suffix.lower() not in _TEXT_EXT or p.stat().st_size > 5 * MB:
            continue
        rel = p.relative_to(site).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        m = _LOCAL_REF_RE.search(text) or _LOCAL_URL_RE.search(text)
        if m:
            errors.append("%s 引用了本机文件路径（%s…）：改成相对路径并把文件复制进 site/" % (rel, text[m.start():m.start() + 60].strip()))
        for rx, label in _SECRET_RES:
            if rx.search(text):
                errors.append("%s 里有%s，发布前必须删掉" % (rel, label))
        if "houdini-agent.com/api" in text:
            warnings.append("%s 调用了社区接口：作品页在沙箱里运行，拿不到登录状态，这些请求会失败" % rel)
        if p.suffix.lower() in (".html", ".htm"):
            left = re.findall(r"\{\{[^{}\n]{1,80}\}\}", text)
            if left:
                errors.append("%s 里还有 %d 处模板占位符没替换（如 %s）" % (rel, len(left), left[0]))
            base = p.parent.relative_to(site)
            for ref in _REF_RE.findall(text):
                ref = ref.strip()
                if not ref or re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|data:|mailto:|#)", ref, re.I):
                    continue
                target = os.path.normpath((base / ref.lstrip("/")).as_posix()).replace("\\", "/")
                if target.startswith(".."):
                    errors.append("%s 引用了 site/ 以外的文件：%s" % (rel, ref))
                elif target.lower() not in rel_set:
                    errors.append("%s 引用的文件不存在：%s" % (rel, ref))
    if errors:
        raise BundleError("介绍页有问题，改好后再发布：\n- " + "\n- ".join(dict.fromkeys(errors)))

    attach = _resolve_files(draft, files)
    if len(attach) > MAX_FILES:
        raise BundleError("附带文件最多 %d 个（现在 %d 个）：可以先把它们打成一个 .zip" % (MAX_FILES, len(attach)))
    names, out_files, files_bytes = set(), [], 0
    for p in attach:
        name = p.name
        if name.lower() in names:
            raise BundleError("附带文件重名：%s（作品包里只保留文件名）" % name)
        names.add(name.lower())
        if p.suffix.lower() in _BLOCKED_FILE_EXT:
            raise BundleError("不能附带可执行文件：%s" % name)
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            raise BundleError("附带文件 %s 有 %s，单个不能超过 200 MB" % (name, fmt_size(size)))
        files_bytes += size
        out_files.append({"name": name, "size": size, "path": str(p)})
    if site_bytes + files_bytes > MAX_ZIP:
        raise BundleError("作品包合计不能超过 300 MB（现在约 %s）" % fmt_size(site_bytes + files_bytes))
    if not out_files:
        warnings.append("没有附带任何工程文件（别人只能看介绍页，不能下载使用）")

    cover = next((site / n for n in COVER_NAMES if (site / n).is_file()), None)
    if cover is None:
        warnings.append("没有封面（site/cover.png|jpg|webp），列表里会用默认图")
    return {
        "draft": str(draft), "index": str(index), "site_files": len(site_files), "site_bytes": site_bytes,
        "files": out_files, "files_bytes": files_bytes, "cover": str(cover) if cover else "",
        "warnings": warnings,
    }


# ---------------- 打包 ----------------

def build_bundle(scan: Dict[str, Any], out_path: Path) -> Path:
    """按 scan_draft 的结果写作品包 zip：site/** + files/<basename>。"""
    site = Path(scan["draft"]) / "site"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".part")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(_iter_site(site)):
            if p.name.startswith(".") or p.name in ("Thumbs.db", "desktop.ini"):
                continue
            arc = "site/" + p.relative_to(site).as_posix()
            z.write(p, arc, compress_type=zipfile.ZIP_STORED if p.suffix.lower() in _STORED_EXT else zipfile.ZIP_DEFLATED)
        for f in scan["files"]:
            p = Path(f["path"])
            z.write(p, "files/" + f["name"],
                    compress_type=zipfile.ZIP_STORED if p.suffix.lower() in _STORED_EXT else zipfile.ZIP_DEFLATED)
    if tmp.stat().st_size > MAX_ZIP:
        tmp.unlink()
        raise BundleError("打包后的作品包超过 300 MB")
    os.replace(tmp, out_path)
    return out_path


def create_draft(slug: str, template: Path, overwrite: bool = False) -> Dict[str, Any]:
    """建草稿目录（site/ files/），site/index.html 用模板起步（已存在的不覆盖，除非 overwrite）。"""
    d = draft_dir(slug)
    site, files = d / "site", d / "files"
    site.mkdir(parents=True, exist_ok=True)
    files.mkdir(parents=True, exist_ok=True)
    index = site / "index.html"
    created = False
    if overwrite or not index.exists():
        shutil.copyfile(template, index)
        created = True
    return {"draft": str(d), "site": str(site), "files": str(files), "index": str(index), "created": created}
