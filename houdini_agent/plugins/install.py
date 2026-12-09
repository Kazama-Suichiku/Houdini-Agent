# -*- coding: utf-8 -*-
"""安装、更新、卸载插件。

来源（stage() 的 source 参数）：
- catalog:<id>                插件目录里的一项（catalog.py）
- owner/repo[/子目录][@ref]   GitHub 仓库；也接受 https://github.com/owner/repo[/tree/<ref>/<子目录>]
- 本机文件夹的绝对路径

流程：先下载 / 复制到暂存区（<用户数据>/plugins_staging/<token>），读出清单交给界面审核
（列出会运行的命令），用户确认后 commit() 才移到 <用户数据>/plugins/<id>。

安全边界：
- 安装的插件只能带 Skills、MCP 服务器、钩子；清单里的 tools / host / prompt 对它们无效（见 plugins.load_manifest）。
- GitHub：先把 ref 解析成 commit，再按这个 commit 逐个下载文件，记下 sha；不跟随符号链接、不下载子模块；
  文件数和总大小有上限；所有路径都必须落在插件目录内。
- 卸载只删插件自己的目录。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Optional

from houdini_agent import plugins
from houdini_agent.utils.app_dirs import data_path

MAX_FILES = 1000
MAX_BYTES = 50 * 1024 * 1024
API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
UA = "HoudiniAgent-plugins"
_WIN_RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}

_lock = threading.Lock()
_staged: Dict[str, dict] = {}
_latest: Dict[str, str] = {}        # 已安装的 GitHub 插件 → 远端最新 commit（check_updates 填）


class InstallError(Exception):
    pass


def staging_root() -> Path:
    return data_path("plugins_staging")


# ─────────────────────────── 来源解析 ───────────────────────────

_GH_URL = re.compile(r"^https?://github\.com/([^/\s]+)/([^/\s#?]+?)(?:\.git)?(?:/tree/([^/\s]+)(/[^\s#?]*)?)?/?(?:[#?].*)?$")
_GH_SPEC = re.compile(r"^(?:github:)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)((?:/[^@\s]+)*)?(?:@([^\s]+))?$")


def parse_source(src: str) -> Dict[str, str]:
    """→ {"type": "catalog", "id"} | {"type": "github", "owner", "repo", "sub", "ref"} | {"type": "local", "path"}。"""
    s = str(src or "").strip().strip('"')
    if not s:
        raise InstallError("没有填写来源")
    if s.startswith("catalog:"):
        return {"type": "catalog", "id": s[8:]}
    if s.startswith("file:///"):
        s = s[8:] if os.name == "nt" else s[7:]
    if os.path.isabs(s) or re.match(r"^[A-Za-z]:[\\/]", s):
        if not Path(s).is_dir():
            raise InstallError("文件夹不存在：%s" % s)
        return {"type": "local", "path": str(Path(s).resolve())}
    m = _GH_URL.match(s)
    if m:
        return {"type": "github", "owner": m.group(1), "repo": m.group(2), "ref": m.group(3) or "",
                "sub": (m.group(4) or "").strip("/")}
    m = _GH_SPEC.match(s)
    if m:
        return {"type": "github", "owner": m.group(1), "repo": m.group(2),
                "sub": (m.group(3) or "").strip("/"), "ref": m.group(4) or ""}
    raise InstallError("看不懂这个来源：%s（支持 owner/repo[/子目录][@分支或标签]、GitHub 链接或本机文件夹）" % s)


def source_text(spec: Dict[str, str]) -> str:
    if spec["type"] == "github":
        s = "github:%s/%s" % (spec["owner"], spec["repo"])
        if spec.get("sub"):
            s += "/" + spec["sub"]
        if spec.get("ref"):
            s += "@" + spec["ref"]
        return s
    if spec["type"] == "local":
        return "local:" + spec["path"]
    return "catalog:" + spec["id"]


# ─────────────────────────── 路径安全 ───────────────────────────

def safe_rel(rel: str) -> str:
    """仓库 / 文件夹里的相对路径：不能是绝对路径，不能有 .. 、冒号、Windows 保留名。返回 posix 形式。"""
    rel = str(rel or "").replace("\\", "/")
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise InstallError("不安全的路径：%r" % rel)
    for p in parts:
        if ":" in p or p.split(".")[0].lower() in _WIN_RESERVED or p != p.rstrip(" ."):
            raise InstallError("不安全的路径：%r" % rel)
    return rel


def _write(dest_root: Path, rel: str, data: bytes) -> None:
    target = (dest_root / safe_rel(rel)).resolve()
    if dest_root.resolve() not in target.parents:
        raise InstallError("不安全的路径：%r" % rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


# ─────────────────────────── GitHub ───────────────────────────

def _http(url: str, timeout: float = 30.0) -> bytes:
    headers = {"User-Agent": UA}
    if url.startswith(API):
        headers["Accept"] = "application/vnd.github+json"
        tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if tok:
            headers["Authorization"] = "Bearer " + tok
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise InstallError("GitHub 上找不到：%s" % url.replace(API + "/repos/", ""))
        if e.code in (403, 429):
            raise InstallError("GitHub 限制了访问频率，过一会儿再试（或设置环境变量 GITHUB_TOKEN）")
        raise InstallError("GitHub 返回 %s：%s" % (e.code, url))
    except (urllib.error.URLError, OSError) as e:
        raise InstallError("连不上 GitHub：%s" % getattr(e, "reason", e))


def _api_json(path: str) -> Any:
    try:
        return json.loads(_http(API + path).decode("utf-8"))
    except ValueError:
        raise InstallError("GitHub 返回了无法解析的数据：%s" % path)


def resolve_sha(owner: str, repo: str, ref: str = "") -> str:
    info = _api_json("/repos/%s/%s/commits/%s" % (owner, repo, urllib.parse.quote(ref or "HEAD", safe="")))
    sha = str((info or {}).get("sha") or "")
    if not re.match(r"^[0-9a-f]{40}$", sha):
        raise InstallError("无法解析 %s/%s@%s 的提交" % (owner, repo, ref or "HEAD"))
    return sha


def fetch_github(owner: str, repo: str, sub: str, ref: str, dest: Path) -> str:
    """把 owner/repo 在 ref 处的子目录 sub 下载到 dest；返回 commit sha。"""
    sha = resolve_sha(owner, repo, ref)
    tree = _api_json("/repos/%s/%s/git/trees/%s?recursive=1" % (owner, repo, sha))
    prefix = (sub.strip("/") + "/") if sub else ""
    blobs = [t for t in (tree.get("tree") or [])
             if t.get("type") == "blob" and str(t.get("path", "")).startswith(prefix)
             and t.get("mode") != "120000" and not str(t.get("path", "")).startswith(".git/")]
    if not blobs:
        raise InstallError("%s/%s 里没有 %s" % (owner, repo, sub or "文件"))
    if tree.get("truncated") and not sub:
        raise InstallError("仓库太大，请指定插件所在的子目录（owner/repo/子目录）")
    if len(blobs) > MAX_FILES:
        raise InstallError("文件太多（%d 个，上限 %d）" % (len(blobs), MAX_FILES))
    total = sum(int(t.get("size") or 0) for t in blobs)
    if total > MAX_BYTES:
        raise InstallError("插件太大（%.1f MB，上限 %d MB）" % (total / 1048576, MAX_BYTES // 1048576))
    rels = [safe_rel(t["path"][len(prefix):]) for t in blobs]

    def one(i):
        url = "%s/%s/%s/%s/%s" % (RAW, owner, repo, sha, urllib.parse.quote(blobs[i]["path"]))
        _write(dest, rels[i], _http(url, timeout=60))
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="plugin-dl") as pool:
        list(pool.map(one, range(len(blobs))))
    return sha


# ─────────────────────────── 本机文件夹 ───────────────────────────

_SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


def copy_local(src: Path, dest: Path) -> None:
    files = []
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not os.path.islink(os.path.join(dirpath, d))]
        for fn in filenames:
            f = Path(dirpath) / fn
            if f.is_symlink():
                continue
            files.append(f)
            if len(files) > MAX_FILES:
                raise InstallError("文件太多（上限 %d 个）" % MAX_FILES)
    total = sum(f.stat().st_size for f in files)
    if total > MAX_BYTES:
        raise InstallError("插件太大（%.1f MB，上限 %d MB）" % (total / 1048576, MAX_BYTES // 1048576))
    for f in files:
        _write(dest, f.relative_to(src).as_posix(), f.read_bytes())


# ─────────────────────────── 规整与清单 ───────────────────────────

def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9._-]+", "-", str(s or "").lower()).strip("-._")
    return s[:64] or "plugin"


def normalize(root: Path, default_id: str) -> bool:
    """没有 plugin.json 的来源补一份：单个 skill（根目录有 SKILL.md）、skills/ 目录、一层 skill 文件夹或 .mcp.json。
    返回 True 表示把根目录的单个 skill 挪进了 skills/<name>/。"""
    if plugins.find_manifest(root):
        return False
    moved = False
    manifest: Dict[str, Any] = {"id": _slug(default_id)}
    if (root / "SKILL.md").is_file():
        from houdini_agent.skills import _parse_skill_md
        rec, err = _parse_skill_md(root / "SKILL.md")
        if rec is None:
            raise InstallError("SKILL.md 无法解析：%s" % err)
        fm = rec["frontmatter"]
        name = _slug(fm.get("name") or default_id)
        inner = root / "skills" / name
        inner.mkdir(parents=True)
        for child in list(root.iterdir()):
            if child.name != "skills":
                shutil.move(str(child), str(inner / child.name))
        manifest.update(id=name, name=name, description=str(fm.get("description") or ""),
                        license=str(fm.get("license") or ""))
        moved = True
    elif (root / "skills").is_dir() and any((d / "SKILL.md").is_file() for d in (root / "skills").iterdir()):
        pass
    elif any((d / "SKILL.md").is_file() for d in root.iterdir() if d.is_dir()):
        manifest["skills"] = "."
    elif not (root / ".mcp.json").is_file():
        raise InstallError("这里没有插件：找不到 plugin.json、SKILL.md、skills/ 或 .mcp.json")
    (root / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return moved


_CATALOG_META = ("name", "name_en", "description", "description_en", "overview", "overview_en", "version",
                 "license", "author", "homepage", "repository", "categories", "icon")


def apply_catalog_meta(root: Path, entry: dict) -> None:
    """目录项的元数据补进清单（清单里已有的不覆盖，id 一律用目录里的），写成根目录的 plugin.json。"""
    mf = plugins.find_manifest(root)
    raw = json.loads(mf.read_text(encoding="utf-8-sig") or "{}") if mf else {}
    if not isinstance(raw, dict):
        raw = {}
    if mf is not None and mf.name == "plugin.json" and mf.parent.name == ".claude-plugin":
        # Claude Code 清单的 name 是 id；我们的清单里 name 是显示名
        raw.setdefault("displayName", raw.get("name"))
        raw.pop("name", None)
    raw["id"] = entry["id"]
    if raw.get("displayName") and "name" not in raw:
        raw["name"] = raw.pop("displayName")
    for k in _CATALOG_META:
        if entry.get(k) and not raw.get(k):
            raw[k] = entry[k]
    # 目录里的中英文说明比上游清单更贴近界面语言：显示名和简介以目录为准
    for k in ("name", "name_en", "description", "description_en", "categories", "icon", "inputs", "mcpServers"):
        if entry.get(k):
            raw[k] = entry[k]
    (root / "plugin.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")


# ─────────────────────────── 暂存 → 安装 ───────────────────────────

def _clean_stale() -> None:
    root = staging_root()
    if not root.is_dir():
        return
    for d in root.iterdir():
        try:
            if d.name not in _staged and time.time() - d.stat().st_mtime > 3600:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def stage(src: str) -> Dict[str, Any]:
    """下载 / 复制到暂存区并读出清单。返回 {"token", "plugin": Plugin, "replaces": 旧版本号或 ""}；失败抛 InstallError。"""
    from houdini_agent.plugins import catalog
    spec = parse_source(src)
    _clean_stale()
    token = uuid.uuid4().hex[:12]
    root = staging_root() / token / "plugin"
    root.mkdir(parents=True)
    meta: Dict[str, Any] = {"source": source_text(spec)}
    try:
        entry = None
        if spec["type"] == "catalog":
            entry = catalog.get(spec["id"])
            if entry is None:
                raise InstallError("插件目录里没有 %s" % spec["id"])
            meta["catalog"] = entry["id"]
            if entry.get("source"):
                gh = parse_source(entry["source"])
                if gh["type"] != "github":
                    raise InstallError("目录项 %s 的来源不是 GitHub" % entry["id"])
                spec = gh
                meta["source"] = source_text(gh)
            else:
                body = dict(entry.get("manifest") or {})
                (root / "plugin.json").write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
        if spec["type"] == "github":
            meta["sha"] = fetch_github(spec["owner"], spec["repo"], spec["sub"], spec["ref"], root)
            if normalize(root, spec["sub"].rsplit("/", 1)[-1] if spec["sub"] else spec["repo"]):
                meta["single_skill"] = True
        elif spec["type"] == "local":
            copy_local(Path(spec["path"]), root)
            if normalize(root, Path(spec["path"]).name):
                meta["single_skill"] = True
        if entry is not None:
            apply_catalog_meta(root, entry)
        if entry is None and catalog.match(meta["source"]):
            meta["catalog"] = catalog.match(meta["source"])
        try:
            p = plugins.load_manifest(root)
        except ValueError as e:
            raise InstallError(str(e))
        existing = plugins.get(p.id)
        if existing is not None and existing.builtin:
            raise InstallError("%s 是内置插件，不能覆盖" % p.id)
        p.install = dict(meta)
    except Exception:
        shutil.rmtree(root.parent, ignore_errors=True)
        raise
    with _lock:
        _staged[token] = {"dir": root, "meta": meta, "id": p.id}
    return {"token": token, "plugin": p, "replaces": (existing.version or "?") if existing else ""}


def discard(token: str) -> None:
    with _lock:
        st = _staged.pop(token, None)
    if st:
        shutil.rmtree(st["dir"].parent, ignore_errors=True)


def commit(token: str) -> plugins.Plugin:
    """把暂存的插件装进 <用户数据>/plugins/<id>（同 id 的旧版本整体替换，启停状态保留）。"""
    with _lock:
        st = _staged.pop(token, None)
    if st is None:
        raise InstallError("这次安装已失效，请重新添加")
    src, pid = st["dir"], st["id"]
    meta = dict(st["meta"], installed_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    (src / plugins.INSTALL_INFO).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    root = plugins.installed_root()
    root.mkdir(parents=True, exist_ok=True)
    dest = root / pid
    old = None
    if dest.exists():
        old = root / (".old-%s-%s" % (pid, token))
        dest.rename(old)
    try:
        shutil.move(str(src), str(dest))
    except Exception:
        if old is not None:
            old.rename(dest)
        raise
    finally:
        shutil.rmtree(src.parent, ignore_errors=True)
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)
    _latest.pop(pid, None)
    plugins.bump()
    p = plugins.get(pid)
    if p is None:
        raise InstallError("安装后读不到插件 %s" % pid)
    return p


def uninstall(pid: str) -> None:
    p = plugins.get(pid)
    if p is None:
        raise InstallError("没有插件 %s" % pid)
    if p.builtin:
        raise InstallError("%s 是内置插件，只能停用" % p.name)
    root = plugins.installed_root().resolve()
    target = p.path.resolve()
    if target.parent != root:
        raise InstallError("插件目录不在 %s 下，没有删除" % root)
    shutil.rmtree(target)
    plugins.forget(pid)
    plugins.drop_inputs(pid)
    _latest.pop(pid, None)
    plugins.bump()


# ─────────────────────────── 更新 ───────────────────────────

def update_source(p: plugins.Plugin) -> str:
    """更新时重新安装用的来源：目录项优先，其次原来的 GitHub / 本机来源。"""
    if p.install.get("catalog"):
        return "catalog:" + p.install["catalog"]
    src = str(p.install.get("source") or "")
    if src.startswith("local:"):
        return src[6:]
    if src.startswith("github:"):
        return src
    raise InstallError("%s 没有记录来源，无法更新" % p.name)


def check_updates() -> Dict[str, str]:
    """查已安装的 GitHub 插件有没有新提交（每个插件一次 API 调用）。返回 {id: 最新 sha}。"""
    for p in plugins.all_plugins():
        src = str(p.install.get("source") or "")
        if p.builtin or not src.startswith("github:") or not p.install.get("sha"):
            continue
        try:
            spec = parse_source(src)
            _latest[p.id] = resolve_sha(spec["owner"], spec["repo"], spec["ref"])
        except InstallError as e:
            print("[plugins] 检查 %s 更新失败: %s" % (p.id, e))
    return dict(_latest)


def update_available(p: plugins.Plugin) -> bool:
    sha = _latest.get(p.id)
    return bool(sha and p.install.get("sha") and sha != p.install["sha"])
