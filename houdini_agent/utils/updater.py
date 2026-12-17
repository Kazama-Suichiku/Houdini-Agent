# -*- coding: utf-8 -*-
"""
Houdini Agent - 自动更新模块

检查新版本：优先读官网的版本清单 latest.json（国内可访问、无 API 限流，且与官网
安装包同步发布），失败再退回 GitHub Releases API。打包版下载新安装包并校验
大小 / sha256 后静默安装。

线程安全：check / download / apply 均可在后台线程调用，
UI 回调通过 Qt Signal 回到主线程。
"""

import base64
import os
import sys
import json
import time
import hashlib
import shutil
import threading
import zipfile
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root
from typing import Optional, Tuple

# ---------- 常量 ----------

GITHUB_OWNER = "Kazama-Suichiku"
GITHUB_REPO = "Houdini-Agent"

# GitHub API 端点 — 基于 Release（而非 branch）。未登录每 IP 每小时仅 60 次，
# 国内共用出口 / 代理下很容易被限流或超时，所以只作备用来源。
_API_LATEST_RELEASE = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"

# 官网版本清单（主来源）：发版时由 deploy/publish_manifest.py 在安装包上传之后写入，
# 内容含版本号、说明首行、安装包直链及其 size / sha256。
_MANIFEST_URL = "https://houdini-agent.com/download/latest.json"


def _manifest_url_override() -> str:
    """环境变量 HA_UPDATE_MANIFEST_URL：换一份版本清单（测试 / 自建镜像，例如
    tools/e2e_update.ps1 在本机起的 http://127.0.0.1:<端口>/latest.json）。
    设了它就只认这份清单：不回退 GitHub，也不加官网稳定直链，更新全程不访问官网。"""
    return (os.environ.get("HA_UPDATE_MANIFEST_URL") or "").strip()

# 项目根目录（VERSION 文件所在目录）
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VERSION_FILE = _PROJECT_ROOT / "VERSION"


def _version_candidates():
    """可能放置 VERSION 的位置（兼容源码运行与 PyInstaller 打包）。
    打包后 __file__ 推导未必可靠，需优先用 _MEIPASS / 可执行文件目录兜底。"""
    roots = []
    mei = getattr(sys, "_MEIPASS", None)        # PyInstaller：VERSION 打到 _internal 根
    if mei:
        roots.append(Path(mei))
    roots.append(_PROJECT_ROOT)                  # 源码：<repo>/VERSION
    try:                                         # 独立程序：exe 同级 / exe 下 _internal
        exe_dir = Path(sys.executable).resolve().parent
        roots.append(exe_dir)
        roots.append(exe_dir / "_internal")
    except Exception:
        pass
    return roots

def _user_state_dir() -> Path:
    """用户级可写目录。打包版装在 Program Files 时安装目录不可写，缓存必须放这里。"""
    return data_root()


# 更新检查缓存（GitHub ETag + release 数据 + 官网清单）。以前放在安装目录的 cache/ 下，
# 装在 Program Files 时写不进去，缓存永远为空。
_ETAG_CACHE_FILE = _user_state_dir() / "update_cache.json"

# ==========================================================
# 版本工具
# ==========================================================

def get_local_version() -> str:
    """读取本地 VERSION 文件，返回版本字符串，失败返回 '0.0.0'。
    依次尝试多个候选位置，兼容源码运行与打包（避免打包后误报 0.0.0）。"""
    for root in _version_candidates():
        try:
            f = root / "VERSION"
            if f.is_file():
                txt = f.read_text(encoding="utf-8").strip()
                if txt:
                    return txt
        except Exception:
            continue
    return "0.0.0"


def _parse_version(v: str) -> Tuple[int, ...]:
    """把 '1.2.1' 解析为 (1, 2, 1) 用于比较"""
    parts = []
    for seg in v.strip().split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def _version_gt(remote: str, local: str) -> bool:
    """remote > local ?"""
    local_parts = _parse_version(local)
    remote_parts = _parse_version(remote)
    return remote_parts > local_parts


# ==========================================================
# ETag 缓存
# ==========================================================

def _load_etag_cache() -> dict:
    """加载 ETag 缓存（包含上次的 ETag 和 release 数据）"""
    try:
        if _ETAG_CACHE_FILE.exists():
            with open(_ETAG_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_etag_cache(data: dict):
    """保存 ETag 缓存"""
    try:
        _ETAG_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_ETAG_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ==========================================================
# 检查更新
# ==========================================================

def _requests():
    try:
        import requests  # type: ignore
    except ImportError:
        lib_dir = str(_PROJECT_ROOT / "lib")
        if lib_dir not in sys.path:
            sys.path.insert(0, lib_dir)
        import requests  # type: ignore
    return requests


def _first_line(text) -> str:
    """说明的首个非空行，去掉 Markdown 标题符号（旧对话框会原样显示 "## xxx"）。"""
    for line in str(text or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line
    return ""


# 可选 Ed25519 清单验签公钥（Base64 编码的 32 字节 raw public key）。
# 留空时兼容未签名清单；一旦配置（或设环境变量 HA_UPDATE_PUBKEY_B64），
# 客户端会强制校验 latest.json 的 signature 字段，防 CDN/镜像篡改。
_MANIFEST_ED25519_PUBKEY_B64: str = ""


def _canonical_manifest_bytes(m: dict) -> bytes:
    """生成用于 Ed25519 签名/验签的规范化 JSON 字节串（剔除 signature 字段）。"""
    clean = {k: v for k, v in m.items() if k != "signature"}
    return json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_manifest(manifest: dict, private_key_b64: str) -> str:
    """使用 Ed25519 私钥（Base64 32 字节 raw seed 或 PEM）为 manifest 生成签名。"""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    raw_in = private_key_b64.strip()
    if raw_in.startswith("-----BEGIN"):
        priv = load_pem_private_key(raw_in.encode("utf-8"), password=None)
    else:
        priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(raw_in))
    sig = priv.sign(_canonical_manifest_bytes(manifest))
    return base64.b64encode(sig).decode("ascii")


def verify_manifest_signature(manifest: dict, pubkey_b64: Optional[str] = None) -> bool:
    """校验 latest.json 的 Ed25519 签名。
    - 未配置公钥时返回 True（向后兼容未签名清单）；
    - 已配置公钥时必须存在合法 signature 且通过 Ed25519 验证。"""
    pk = (pubkey_b64 if pubkey_b64 is not None else (
        os.environ.get("HA_UPDATE_PUBKEY_B64") or _MANIFEST_ED25519_PUBKEY_B64
    )).strip()
    if not pk:
        return True
    sig_b64 = manifest.get("signature") if isinstance(manifest, dict) else None
    if not isinstance(sig_b64, str) or not sig_b64.strip():
        return False
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        if pk.startswith("-----BEGIN"):
            pub = load_pem_public_key(pk.encode("utf-8"))
        else:
            pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(pk))
        pub.verify(base64.b64decode(sig_b64.strip()), _canonical_manifest_bytes(manifest))
        return True
    except Exception:
        return False


def _valid_manifest(m) -> bool:
    if not (isinstance(m, dict) and isinstance(m.get("version"), str) and m["version"].strip()
            and isinstance(m.get("installer"), dict) and m["installer"].get("url")):
        return False
    return verify_manifest_signature(m)


def _fetch_manifest(requests, timeout):
    """官网版本清单。返回 (manifest | None, 错误描述)。"""
    try:
        resp = requests.get(_manifest_url_override() or _MANIFEST_URL, timeout=timeout,
                            headers={"Cache-Control": "no-cache", "Accept": "application/json"})
        if resp.status_code != 200:
            return None, "官网版本清单返回 %s" % resp.status_code
        m = resp.json()
        if not _valid_manifest(m):
            return None, "官网版本清单格式异常"
        return m, ""
    except Exception as e:
        return None, "官网版本清单不可达（%s）" % type(e).__name__


def _fetch_github(requests, cache, timeout):
    """GitHub latest release。返回 (release_data | None, 错误描述)。
    304 = 确认未变化，返回缓存数据（视为最新结果）；403 / 超时等返回 None，交给上层判断。"""
    headers = {"Accept": "application/vnd.github.v3+json"}
    if cache.get("etag") and cache.get("release_data"):
        headers["If-None-Match"] = cache["etag"]
    try:
        resp = requests.get(_API_LATEST_RELEASE, headers=headers, timeout=timeout)
    except Exception as e:
        if "Timeout" in type(e).__name__:
            return None, "连接 GitHub 超时"
        return None, "连接 GitHub 失败（%s）" % type(e).__name__
    if resp.status_code == 304:
        return cache.get("release_data") or None, ""
    if resp.status_code == 403:
        return None, "GitHub API 限流 (403)"
    if resp.status_code == 404:
        return None, "暂无 Release 版本"
    if resp.status_code != 200:
        return None, "GitHub API 返回 %s" % resp.status_code
    data = resp.json()
    cache["etag"] = resp.headers.get("ETag", "")
    cache["release_data"] = data
    return data, ""


def _release_version(data) -> str:
    return str((data or {}).get("tag_name", "") or "").lstrip("vV")


def _fill_from_manifest(result, m):
    result["remote_version"] = m["version"].strip().lstrip("vV")
    result["release_name"] = m.get("name") or ("v" + result["remote_version"])
    result["release_notes"] = _first_line(m.get("notes", ""))
    result["source"] = "manifest"
    # 服务端开关（清单带签名，可信）：检查间隔、是否允许后台自动下载 / 到期自动重启
    try:
        hrs = float(m.get("check_interval_hours") or 0)
    except (TypeError, ValueError):
        hrs = 0
    if hrs > 0:
        result["check_interval_hours"] = min(max(hrs, 0.25), 24.0)
    if m.get("auto_update") is False:
        result["auto_update"] = False


def _fill_from_release(result, data):
    result["remote_version"] = _release_version(data)
    result["release_name"] = data.get("name", "") or data.get("tag_name", "")
    result["release_notes"] = _first_line(data.get("body", ""))
    result["source"] = "github"


def check_update(timeout: float = 8.0) -> dict:
    """检查是否有新版本：官网清单 → GitHub API → 本地缓存。

    两个来源都失败时才用缓存：缓存里有更新的版本就照常提示（标记 stale）；
    否则如实报错，不再拿旧数据声称"已是最新版本"。

    Returns:
        {
            'has_update': bool,
            'local_version': str,
            'remote_version': str,
            'release_name': str,
            'release_notes': str,    # 说明首行（已去掉 Markdown 标题符号）
            'error': str,            # 出错信息（成功为 ''）
            'source': str,           # manifest | github | cache
            'stale': bool,           # True = 网络失败，结果来自缓存
        }
    """
    result = {
        'has_update': False,
        'local_version': get_local_version(),
        'remote_version': '',
        'release_name': '',
        'release_notes': '',
        'error': '',
        'source': '',
        'stale': False,
    }
    requests = _requests()
    cache = _load_etag_cache()
    errors = []

    m, err = _fetch_manifest(requests, timeout)
    if m:
        cache["manifest"] = m
        _save_etag_cache(cache)
        _fill_from_manifest(result, m)
    else:
        errors.append(err)
        data, err = (None, "") if _manifest_url_override() else _fetch_github(requests, cache, timeout)
        if data:
            _save_etag_cache(cache)
            _fill_from_release(result, data)
        else:
            errors.append(err)

    if not result["remote_version"]:
        # 两个来源都失败：退回缓存里版本更高的那份
        cand = []
        if _valid_manifest(cache.get("manifest")):
            cand.append(("m", cache["manifest"]["version"].strip().lstrip("vV")))
        if _release_version(cache.get("release_data")):
            cand.append(("g", _release_version(cache.get("release_data"))))
        cand.sort(key=lambda c: _parse_version(c[1]), reverse=True)
        if cand and _version_gt(cand[0][1], result["local_version"]):
            if cand[0][0] == "m":
                _fill_from_manifest(result, cache["manifest"])
            else:
                _fill_from_release(result, cache["release_data"])
            result["source"] = "cache"
            result["stale"] = True
        else:
            result["error"] = "无法连接更新服务器：%s。暂时无法确认是否有新版本，请稍后重试" % (
                "；".join(e for e in errors if e) or "未知错误")
            return result

    if not result["remote_version"]:
        result["error"] = "无法解析远程版本号"
        return result
    result["has_update"] = _version_gt(result["remote_version"], result["local_version"])
    return result


# ==========================================================
# 升级后的「新功能」提示与失败记录
# ==========================================================

def _seen_file() -> Path:
    return _user_state_dir() / "last_seen_version"


def whats_new() -> Optional[dict]:
    """升级后首次启动：返回 {"version"}（界面弹「新功能」，内容读 docs/release_notes.json）；首次安装或已看过返回 None。"""
    cur = get_local_version()
    f = _seen_file()
    try:
        seen = f.read_text(encoding="utf-8").strip()
    except OSError:
        seen = ""
    if not seen or not _version_gt(cur, seen):
        if seen != cur:
            mark_whats_new_seen()
        return None
    return {"version": cur}


def mark_whats_new_seen() -> None:
    try:
        f = _seen_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(get_local_version(), encoding="utf-8")
    except OSError:
        pass


def _failed_file() -> Path:
    return _user_state_dir() / "update_failed.json"


def record_update_failed(version: str, reason: str = "") -> None:
    """新版没能启动起来并已回滚：记下版本，界面提示"上次更新没有完成"，且不再自动下载同一版本。"""
    try:
        f = _failed_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"version": str(version).lstrip("vV"), "reason": reason,
                                 "time": time.time()}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def failed_update() -> Optional[dict]:
    """仍高于当前版本的失败记录 {"version", "reason"}；没有返回 None。"""
    try:
        d = json.loads(_failed_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(d, dict) and d.get("version") and _version_gt(str(d["version"]), get_local_version()):
        return d
    clear_update_failed()
    return None


def clear_update_failed() -> None:
    try:
        _failed_file().unlink()
    except OSError:
        pass


# ==========================================================
# 应用内更新（打包 exe）：下载安装包资产 → 拉起 Inno 静默覆盖安装
# ==========================================================

# 官网稳定直链（release 资产取不到时的兜底，始终指向最新版）
_STABLE_INSTALLER_URL = "https://houdini-agent.com/download/HoudiniAgent-Setup.exe"


def installer_sources(cache=None) -> list:
    """按优先级列出可下载的安装包来源 [{'url','size','sha256','label'}]，只包含"最新已知版本"的来源：
    官网清单（带 sha256）→ GitHub 资产（带 size）→ 官网稳定链接（用清单的 sha256 校验，
    挡住稳定链接还没换成新版的情况）。"""
    cache = cache if cache is not None else _load_etag_cache()
    m = cache.get("manifest") if _valid_manifest(cache.get("manifest")) else None
    rel = cache.get("release_data") or {}
    mv = m["version"].strip().lstrip("vV") if m else ""
    rv = _release_version(rel)
    target = mv if _parse_version(mv or "0") >= _parse_version(rv or "0") else rv
    out = []
    if m and mv == target:
        inst = m["installer"]
        out.append({"url": inst["url"], "size": int(inst.get("size") or 0),
                    "sha256": str(inst.get("sha256") or "").lower(), "label": "官网"})
    if rv and rv == target:
        for a in (rel.get("assets") or []):
            name = str(a.get("name") or "")
            if name.startswith("HoudiniAgent-Setup") and name.endswith(".exe") and a.get("browser_download_url"):
                sha = ""
                if m and mv == rv:
                    sha = str(m["installer"].get("sha256") or "").lower()
                out.append({"url": str(a["browser_download_url"]), "size": int(a.get("size") or 0),
                            "sha256": sha, "label": "GitHub"})
                break
    if not _manifest_url_override() and not any(o["url"] == _STABLE_INSTALLER_URL for o in out):
        sha = str(m["installer"].get("sha256") or "").lower() if (m and mv == target) else ""
        size = int(m["installer"].get("size") or 0) if (m and mv == target) else 0
        out.append({"url": _STABLE_INSTALLER_URL, "size": size, "sha256": sha, "label": "官网稳定链接"})
    return out


def _file_sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download_one(requests, src, target, _p, min_size=1024 * 1024, max_retries=3):
    """下载单个来源并校验，支持 HTTP Range 断点续传与瞬断重试。成功返回 ''，失败返回原因。"""
    exp_size = int(src.get("size") or 0)
    exp_sha = str(src.get("sha256") or "").lower()
    last_err = ""

    for attempt in range(max_retries):
        existing = 0
        try:
            if os.path.isfile(target):
                existing = os.path.getsize(target)
        except OSError:
            existing = 0

        # 本地残留分片已达到/超过预期大小：先校验，直接命中则免重下，损坏则清空重下
        if exp_size and existing >= exp_size:
            if existing == exp_size and (not exp_sha or _file_sha256(target) == exp_sha):
                _p(99)
                return ""
            try:
                os.remove(target)
            except OSError:
                pass
            existing = 0

        headers = {"Range": f"bytes={existing}-"} if existing > 0 else {}
        try:
            resp = requests.get(src["url"], stream=True, timeout=60, headers=headers)
            status = getattr(resp, "status_code", 200)
            if status == 416:
                # 服务端范围不合法（分片过期/已下完），清掉从头下
                try:
                    os.remove(target)
                except OSError:
                    pass
                existing = 0
                resp = requests.get(src["url"], stream=True, timeout=60)
                status = getattr(resp, "status_code", 200)
            resp.raise_for_status()

            resuming = (existing > 0 and status == 206)
            mode = "ab" if resuming else "wb"
            done = existing if resuming else 0
            clen = int(resp.headers.get("content-length", 0) or 0)
            total = (done + clen) if (resuming and clen > 0) else (clen or exp_size or 0)

            with open(target, mode) as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        done += len(chunk)
                        if total > 0:
                            _p(min(99, done * 100 / total))

            if exp_size and done != exp_size:
                last_err = "文件大小不符（%d / %d）" % (done, exp_size)
                # 网络提前截断时保留分片，下次携带 Range 头断点续传
                if attempt + 1 < max_retries and 0 < done < exp_size:
                    time.sleep(0.3 * (attempt + 1))
                    continue
                try:
                    os.remove(target)
                except OSError:
                    pass
                return last_err
            if done < min_size:
                last_err = "下载内容异常（%d 字节）" % done
                try:
                    os.remove(target)
                except OSError:
                    pass
                return last_err
            if exp_sha and _file_sha256(target) != exp_sha:
                try:
                    os.remove(target)
                except OSError:
                    pass
                return "校验值不符（可能下载到了旧版安装包）"
            return ""
        except Exception as e:
            last_err = str(e) or type(e).__name__
            if attempt + 1 < max_retries:
                time.sleep(0.6 * (attempt + 1))
                continue
            return last_err

    return last_err or "下载失败"


def _updates_dir() -> Path:
    return _user_state_dir() / "updates"


def _staged_meta_file() -> Path:
    return _updates_dir() / "staged.json"


def _staged_roots(writable: bool = True):
    """补丁 / 全量包解压到哪：安装目录可写时放在安装目录里（_update_staged），和安装目录同一个盘，
    重启换入时只是改名；放用户目录的话装在别的盘上要先跨盘拷几百 MB，重启要多等几十秒。"""
    roots = [_updates_dir() / "staged"]
    if writable and getattr(sys, "frozen", False):
        roots.insert(0, app_install_dir() / "_update_staged")
    return roots


def app_install_dir() -> Path:
    """返回当前应用安装根目录（打包版 = exe 所在目录；源码模式 = 仓库根）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return _PROJECT_ROOT


def is_dir_writable(path) -> bool:
    """探测目录当前权限是否可直接写入/替换文件（区分用户目录安装与 Program Files 只读安装）。"""
    p = Path(path)
    if not p.is_dir():
        return False
    probe = p / (".ha_write_probe_%d" % os.getpid())
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        try:
            if probe.exists():
                probe.unlink()
        except OSError:
            pass
        return False


# 增量补丁（HoudiniAgent-Patch-<ver>.zip）覆盖范围：应用代码（_internal/houdini_agent、shared，
# 以源文件 + .pyc 存放，不在 exe 里）、bridge_payload、更新日志、VERSION。
# 其余冻结运行时（exe、Python、PySide6…）用 RUNTIME_HASH 校验：两版一致才能只下补丁。
PATCH_LAYER_ITEMS = (
    "_internal/VERSION",
    "_internal/RUNTIME_HASH",
    "_internal/houdini_agent",
    "_internal/bridge_payload",
    "_internal/shared",
    "_internal/docs",
)

_PATCH_SKIP_PREFIXES = (
    "_internal/houdini_agent/",
    "_internal/bridge_payload/",
    "_internal/shared/",
    "_internal/docs/",
    "_internal/config/",
    "_internal/cache/",
    "_update_bak/",
    "_update_new/",
    "_update_staged/",
)
_PATCH_SKIP_EXACT = frozenset({
    "_internal/VERSION",
    "_internal/RUNTIME_HASH",
})


def compute_runtime_hash(app_dir) -> str:
    """计算冻结运行时指纹（排除业务层与卸载/更新临时文件）。
    两个版本的 runtime_hash 相同，即可直接下 ~1.5 MB 差异包，免下 110 MB 全量包！"""
    root = Path(app_dir)
    if not root.is_dir():
        return ""
    entries = []
    for dp, dns, fns in os.walk(root):
        dns.sort()
        fns.sort()
        for fn in fns:
            full = Path(dp) / fn
            rel = full.relative_to(root).as_posix()
            if rel in _PATCH_SKIP_EXACT or any(rel.startswith(p) for p in _PATCH_SKIP_PREFIXES):
                continue
            low = fn.lower()
            if low.startswith("unins") and low.endswith((".exe", ".dat", ".msg")):
                continue
            if rel.startswith(("config/", "cache/", "trainData/")):
                continue
            try:
                sz = full.stat().st_size
                sha = _file_sha256(full)
            except OSError:
                continue
            entries.append(f"{rel}|{sz}|{sha}")
    h = hashlib.sha256()
    for line in sorted(entries):
        h.update((line + "\n").encode("utf-8"))
    return h.hexdigest()


def get_local_runtime_hash() -> str:
    """读取本机已安装的运行时指纹（_internal/RUNTIME_HASH）。旧版无此文件时返回空串。"""
    p = app_install_dir() / "_internal" / "RUNTIME_HASH"
    try:
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return ""


def patch_zip_sources(cache=None) -> list:
    """列出可用的轻量化差异更新包（HoudiniAgent-Patch-<ver>.zip）来源（官网 + GitHub 镜像）。"""
    cache = cache if cache is not None else _load_etag_cache()
    m = cache.get("manifest") if _valid_manifest(cache.get("manifest")) else None
    rel = cache.get("release_data") or {}
    mv = m["version"].strip().lstrip("vV") if m else ""
    rv = _release_version(rel)
    target = mv if _parse_version(mv or "0") >= _parse_version(rv or "0") else rv
    out = []
    pz = (m or {}).get("patch_zip") if (m and mv == target) else None
    pz_sha = str(pz.get("sha256") or "").lower() if isinstance(pz, dict) else ""
    pz_rt = str(pz.get("runtime_hash") or "").strip().lower() if isinstance(pz, dict) else ""
    if isinstance(pz, dict) and pz.get("url") and pz_rt:
        out.append({
            "url": str(pz["url"]),
            "size": int(pz.get("size") or 0),
            "sha256": pz_sha,
            "runtime_hash": pz_rt,
            "version": target,
            "label": "官网增量补丁",
        })
    if rv and rv == target and pz_rt:
        expected_name = f"HoudiniAgent-Patch-{target}.zip"
        for a in (rel.get("assets") or []):
            if str(a.get("name") or "") == expected_name and a.get("browser_download_url"):
                out.append({
                    "url": str(a["browser_download_url"]),
                    "size": int(a.get("size") or 0),
                    "sha256": pz_sha,
                    "runtime_hash": pz_rt,
                    "version": target,
                    "label": "GitHub 增量补丁",
                })
                break
    return out


def full_zip_sources(cache=None) -> list:
    """列出可用的应用静默更新包（HoudiniAgent-Full-<ver>.zip）来源（官网 + GitHub 镜像兜底）。"""
    cache = cache if cache is not None else _load_etag_cache()
    m = cache.get("manifest") if _valid_manifest(cache.get("manifest")) else None
    rel = cache.get("release_data") or {}
    mv = m["version"].strip().lstrip("vV") if m else ""
    rv = _release_version(rel)
    target = mv if _parse_version(mv or "0") >= _parse_version(rv or "0") else rv
    out = []
    az = (m or {}).get("full_zip") if (m and mv == target) else None
    az_sha = str(az.get("sha256") or "").lower() if isinstance(az, dict) else ""
    if isinstance(az, dict) and az.get("url"):
        out.append({
            "url": str(az["url"]),
            "size": int(az.get("size") or 0),
            "sha256": az_sha,
            "version": target,
            "label": "官网更新包",
        })
    if rv and rv == target:
        expected_name = f"HoudiniAgent-Full-{target}.zip"
        for a in (rel.get("assets") or []):
            if str(a.get("name") or "") == expected_name and a.get("browser_download_url"):
                out.append({
                    "url": str(a["browser_download_url"]),
                    "size": int(a.get("size") or 0),
                    "sha256": az_sha,
                    "version": target,
                    "label": "GitHub 更新包",
                })
                break
    return out


def _apply_lock_file() -> Path:
    """替换脚本运行期间存在：第一行是脚本的进程号，第二行是它正在替换的安装目录。"""
    return _updates_dir() / "applying.lock"


def _relaunch_request_file() -> Path:
    """替换期间用户又打开了应用：留下它，脚本结束后（不论成败）打开应用。"""
    return _updates_dir() / "relaunch.request"


def _pending_verify_file() -> Path:
    return _updates_dir() / "pending_verify.json"


def _rollback_dir() -> Path:
    return _updates_dir() / "rollback"


def _cleanup_old_staged(keep_ver=None):
    """清理暂存目录（用户目录 updates/staged、安装目录 _update_staged）里不再需要的旧版本。"""
    keep_names = set()
    if keep_ver:
        keep_names.add(str(keep_ver))
        keep_names.add(f"{keep_ver}-patch")
        keep_names.add("HoudiniAgent-Setup-%s.exe" % keep_ver)
    for sdir in _staged_roots():
        if not sdir.is_dir():
            continue
        for item in sdir.iterdir():
            if item.name in keep_names:
                continue
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink()
            except OSError:
                pass
        if sdir.name == "_update_staged":
            try:
                sdir.rmdir()        # 空了就删，不在安装目录里留空文件夹
            except OSError:
                pass


def clear_staged_update():
    """清除已暂存的更新元数据与文件。"""
    try:
        mf = _staged_meta_file()
        if mf.is_file():
            mf.unlink()
    except OSError:
        pass
    _cleanup_old_staged(keep_ver=None)


def _read_staged_version_file(staged_dir: Path) -> str:
    for rel in ("_internal/VERSION", "VERSION"):
        f = staged_dir / rel
        if f.is_file():
            try:
                return f.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    return ""


def get_staged_update():
    """读取并校验已后台下载就绪的暂存更新。
    若本机版本已追平或超过暂存版本，自动清理暂存并返回 None。"""
    mf = _staged_meta_file()
    if not mf.is_file():
        return None
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    ver = str(data.get("version") or "").strip().lstrip("vV")
    if not ver or not _version_gt(ver, get_local_version()):
        clear_staged_update()
        return None
    if not data.get("staged_at"):
        try:
            data["staged_at"] = mf.stat().st_mtime        # 暂存时间：到期自动重启用
        except OSError:
            pass
    mode = str(data.get("mode") or "")
    if mode == "patch":
        sd = Path(str(data.get("staged_dir") or ""))
        if not sd.is_dir():
            return None
        sver = _read_staged_version_file(sd)
        if not sver or sver != ver:
            return None
        req_rt = str(data.get("runtime_hash") or "").strip().lower()
        cur_rt = get_local_runtime_hash().lower()
        if req_rt and cur_rt != req_rt:
            return None
        return data
    if mode == "swap":
        sd = Path(str(data.get("staged_dir") or ""))
        exe = sd / "Houdini Agent.exe"
        if not (sd.is_dir() and exe.is_file()):
            return None
        sver = _read_staged_version_file(sd)
        if sver and sver != ver:
            return None
        return data
    if mode == "installer":
        ip = Path(str(data.get("path") or ""))
        if not ip.is_file():
            return None
        exp_sz = int(data.get("size") or 0)
        if exp_sz and ip.stat().st_size != exp_sz:
            return None
        return data
    return None


def _replace_dir(src, dst, tries=20, delay=0.5):
    """把刚解压好的目录改名到位。刚写出的几千个文件常被索引 / 杀毒等进程短暂打开，
    Windows 上目录改名会因此报 PermissionError：等一会儿重试，而不是直接放弃这个更新包。"""
    for i in range(tries):
        try:
            os.replace(str(src), str(dst))
            return
        except PermissionError:
            if i + 1 == tries:
                raise
            time.sleep(delay)


# 进程级单飞下载锁：后台 silentUpdateCheck 正在下载时，用户手动点「立即更新」
# 会直接挂载到同一个下载任务接收进度并共享结果，彻底杜绝双线程写同一文件踩踏。
_STAGE_LOCK = threading.Lock()
_INFLIGHT_STAGE: Optional[dict] = None


def stage_update(progress_callback=None, cache=None) -> dict:
    """后台静默下载并预解压/校验新版更新包（单飞去重），供重启或关闭应用时秒级切换。
    优先级：
    1. mode='patch'：安装目录可写 + 本机 RUNTIME_HASH 与清单 patch_zip.runtime_hash 一致
       → 仅下载 ~1.5 MB 业务层增量补丁（秒下、抗 Houdini 文件锁、免 UAC）；
    2. mode='swap'：安装目录可写 + 有 full_zip（官网或 GitHub 镜像）
       → 下载全量应用包并预解压，支持跨盘先预拷贝再同盘原子替换；
    3. mode='installer'：只读目录或上述均不可用 → 预下载校验好的 .exe 安装包。
    以上全是 Windows 的发布物和替换流程；macOS / Linux 只做版本检查，提示去官网下载。"""
    global _INFLIGHT_STAGE
    if os.name != "nt":
        return {"success": False, "staged": None,
                "error": "macOS / Linux 暂不支持自动更新，请到 houdini-agent.com 下载新版"}

    with _STAGE_LOCK:
        if _INFLIGHT_STAGE is not None:
            flight = _INFLIGHT_STAGE
            if progress_callback:
                flight["callbacks"].append(progress_callback)
                try:
                    progress_callback(int(flight["last_pct"]))
                except Exception:
                    pass
            wait_event = flight["event"]
            is_owner = False
        else:
            flight = {
                "event": threading.Event(),
                "callbacks": [progress_callback] if progress_callback else [],
                "last_pct": 0,
                "result": None,
            }
            _INFLIGHT_STAGE = flight
            wait_event = flight["event"]
            is_owner = True

    if not is_owner:
        wait_event.wait(timeout=600)
        return dict(flight["result"] or {"success": False, "cached": False, "staged": None, "error": "等待后台下载超时"})

    def _p(pct):
        val = int(pct)
        with _STAGE_LOCK:
            flight["last_pct"] = val
            cbs = list(flight["callbacks"])
        for cb in cbs:
            try:
                cb(val)
            except Exception:
                pass

    try:
        res = _stage_update_impl(_p, cache=cache)
    except Exception as e:
        res = {"success": False, "cached": False, "staged": None, "error": str(e)}
    finally:
        with _STAGE_LOCK:
            flight["result"] = res
            flight["event"].set()
            if _INFLIGHT_STAGE is flight:
                _INFLIGHT_STAGE = None
    return res


def _stage_update_impl(_p, cache=None) -> dict:
    cache = cache if cache is not None else _load_etag_cache()
    m = cache.get("manifest") if _valid_manifest(cache.get("manifest")) else None
    rel = cache.get("release_data") or {}
    mv = m["version"].strip().lstrip("vV") if m else ""
    rv = _release_version(rel)
    target_ver = mv if _parse_version(mv or "0") >= _parse_version(rv or "0") else rv
    if not target_ver or not _version_gt(target_ver, get_local_version()):
        clear_staged_update()
        return {"success": False, "up_to_date": True, "staged": None, "error": ""}

    existing = get_staged_update()
    if existing and existing.get("version") == target_ver:
        _p(100)
        return {"success": True, "cached": True, "staged": existing, "error": ""}

    requests = _requests()
    notes = _first_line((m or {}).get("notes", "") or (rel or {}).get("body", ""))
    rel_name = (m or {}).get("name") or (rel or {}).get("name") or ("v" + target_ver)
    writable = is_dir_writable(app_install_dir())
    staged_root = _staged_roots(writable)[0]
    staged_root.mkdir(parents=True, exist_ok=True)
    inst_root = _updates_dir() / "staged"          # 安装包（installer 模式）不用和安装目录同盘
    inst_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = _updates_dir() / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    # 每个没用上的来源记一条原因：全部失败时一起报出来，不只剩最后一个来源的错误
    errors = []

    # 1) 最快路径：轻量化增量补丁包（~1.5 MB），仅当本机 RUNTIME_HASH 与清单一致且目录可写
    local_rt = get_local_runtime_hash().lower() if writable else ""
    if writable and local_rt:
        patches = [p for p in patch_zip_sources(cache)
                   if p.get("version") == target_ver and p.get("runtime_hash") == local_rt]
        for src in patches:
            zip_path = tmp_dir / ("HoudiniAgent-Patch-%s.zip.part" % target_ver)
            try:
                err = _download_one(requests, src, str(zip_path), lambda pct: _p(int(pct * 0.85)), min_size=128)
                if not err:
                    extract_tmp = staged_root / ("%s-patch.tmp" % target_ver)
                    final_dir = staged_root / ("%s-patch" % target_ver)
                    if extract_tmp.exists():
                        shutil.rmtree(extract_tmp, ignore_errors=True)
                    with zipfile.ZipFile(str(zip_path), "r") as zf:
                        zf.extractall(str(extract_tmp))
                    if _read_staged_version_file(extract_tmp) == target_ver:
                        if final_dir.exists():
                            shutil.rmtree(final_dir, ignore_errors=True)
                        _replace_dir(extract_tmp, final_dir)
                        meta = {
                            "version": target_ver,
                            "name": rel_name,
                            "notes": notes,
                            "mode": "patch",
                            "staged_dir": str(final_dir),
                            "runtime_hash": local_rt,
                            "sha256": src.get("sha256") or "",
                            "writable": True,
                        }
                        _staged_meta_file().write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                        _cleanup_old_staged(keep_ver=target_ver)
                        _p(100)
                        return {"success": True, "cached": False, "staged": meta, "error": ""}
                    shutil.rmtree(extract_tmp, ignore_errors=True)
                    err = "补丁包里的版本号不是 %s" % target_ver
            except Exception as e:
                err = str(e) or type(e).__name__
            finally:
                try:
                    if zip_path.exists():
                        zip_path.unlink()
                except OSError:
                    pass
            errors.append("%s：%s" % (src.get("label") or src["url"], err))

    # 2) 全量静默原子替换（支持官网 + GitHub 镜像兜底，带 HTTP Range 断点续传）
    zips = [z for z in full_zip_sources(cache) if z.get("version") == target_ver] if writable else []
    for src in zips:
        zip_path = tmp_dir / ("HoudiniAgent-Full-%s.zip.part" % target_ver)
        try:
            err = _download_one(requests, src, str(zip_path), lambda pct: _p(int(pct * 0.85)))
            if not err:
                extract_tmp = staged_root / ("%s.tmp" % target_ver)
                final_dir = staged_root / target_ver
                if extract_tmp.exists():
                    shutil.rmtree(extract_tmp, ignore_errors=True)
                with zipfile.ZipFile(str(zip_path), "r") as zf:
                    zf.extractall(str(extract_tmp))
                # 兼容 zip 顶层带一层 "Houdini Agent/" 目录或直接平铺文件
                cand = extract_tmp
                if not (cand / "Houdini Agent.exe").is_file():
                    sub = extract_tmp / "Houdini Agent"
                    if (sub / "Houdini Agent.exe").is_file():
                        cand = sub
                if (cand / "Houdini Agent.exe").is_file():
                    if final_dir.exists():
                        shutil.rmtree(final_dir, ignore_errors=True)
                    if cand == extract_tmp:
                        _replace_dir(extract_tmp, final_dir)
                    else:
                        _replace_dir(cand, final_dir)
                        shutil.rmtree(extract_tmp, ignore_errors=True)
                    meta = {
                        "version": target_ver,
                        "name": rel_name,
                        "notes": notes,
                        "mode": "swap",
                        "staged_dir": str(final_dir),
                        "sha256": src.get("sha256") or "",
                        "writable": True,
                    }
                    _staged_meta_file().write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                    _cleanup_old_staged(keep_ver=target_ver)
                    _p(100)
                    return {"success": True, "cached": False, "staged": meta, "error": ""}
                shutil.rmtree(extract_tmp, ignore_errors=True)
                try:
                    if zip_path.exists():
                        zip_path.unlink()
                except OSError:
                    pass
                err = "更新包里没有 Houdini Agent.exe"
        except Exception as e:
            err = str(e) or type(e).__name__
        finally:
            # 仅当完整解包后才删 zip；若网络中途断开则保留 .part 供下次断点续传
            if (staged_root / target_ver / "Houdini Agent.exe").is_file():
                try:
                    if zip_path.exists():
                        zip_path.unlink()
                except OSError:
                    pass
        errors.append("%s：%s" % (src.get("label") or src["url"], err))

    # 3) 回退：静默预下载并校验安装包到 staged 目录（点击重启无需再等下载）
    sources = installer_sources(cache)
    inst_target = inst_root / ("HoudiniAgent-Setup-%s.exe" % target_ver)
    part_target = inst_root / ("HoudiniAgent-Setup-%s.exe.part" % target_ver)
    skipped = list(errors)
    for src in sources:
        _p(0)
        try:
            err = _download_one(requests, src, str(part_target), _p)
        except Exception as e:
            err = str(e) or type(e).__name__
        if not err:
            os.replace(str(part_target), str(inst_target))
            meta = {
                "version": target_ver,
                "name": rel_name,
                "notes": notes,
                "mode": "installer",
                "path": str(inst_target),
                "size": inst_target.stat().st_size,
                "sha256": src.get("sha256") or "",
                "writable": writable,
            }
            if skipped:
                meta["skipped"] = skipped      # 为什么没用上增量补丁 / 全量包（诊断用）
            _staged_meta_file().write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            _cleanup_old_staged(keep_ver=target_ver)
            _p(100)
            return {"success": True, "cached": False, "staged": meta, "error": ""}
        errors.append("%s：%s" % (src.get("label") or src["url"], err))
    return {"success": False, "cached": False, "staged": None,
            "error": "；".join(errors) or "没有可用的下载地址"}


def can_apply_silently_on_exit(staged=None) -> bool:
    """关闭应用时能否完全无感、免 UAC 地在后台自动完成更新。"""
    if not getattr(sys, "frozen", False):
        return False
    st = staged if staged is not None else get_staged_update()
    if not isinstance(st, dict):
        return False
    if st.get("mode") in ("patch", "swap"):
        return is_dir_writable(app_install_dir())
    if st.get("mode") == "installer":
        return bool(st.get("writable")) and is_dir_writable(app_install_dir())
    return False


_SWAP_SCRIPT_TEMPLATE = r"""param(
    [int]$WaitPid,
    [string]$AppDir,
    [string]$StagedDir,
    [string]$MetaFile,
    [int]$Relaunch,
    [string]$LogFile,
    [string]$Mode = "swap",
    [string]$LockFile = "",
    [string]$VerifyFile = "",
    [string]$RollbackDir = "",
    [string]$FromVer = "",
    [string]$ToVer = "",
    [string]$FailedFile = "",
    [string]$RelaunchFile = "",
    [int]$SetupPid = 0,
    [string]$SetupLog = "",
    [string]$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{B7E4B9C2-3A6D-4F18-9C2E-1D5A7F0E9C44}_is1"
)
$ErrorActionPreference = "Stop"

function Log($m) {
    try {
        Add-Content -Path $LogFile -Value ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] " + $m) -Encoding UTF8
    } catch {}
}

function ShouldPreserve($name) {
    $keep = @("config", "cache", "trainData", "_update_bak", "_update_new", "_update_staged", "_update_failed")
    if ($keep -contains $name) { return $true }
    if ($name -match '^unins\d+\.(exe|dat|msg)$') { return $true }
    return $false
}

# Processes started from the install folder (other app windows, a slow-exiting old app).
function AppProcs {
    $root = [System.IO.Path]::GetFullPath($AppDir).TrimEnd('\') + '\'
    @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.ProcessId -ne $PID -and $_.ExecutablePath -and
        $_.ExecutablePath.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)
    })
}

# Plain rename on the same volume: it either happens completely or not at all
# (Move-Item may fall back to copy + delete and leave half a folder behind).
function MoveEntry($src, $dst) {
    if (Test-Path -LiteralPath $src -PathType Container) {
        [System.IO.Directory]::Move($src, $dst)
    } else {
        [System.IO.File]::Move($src, $dst)
    }
}

# Files that were just written (the staged copy) or just closed are often held open for a moment
# by indexing / antivirus; a directory rename then fails with "access denied". Retry for ~10 s.
function MoveWithRetry($src, $dst) {
    $lastErr = $null
    for ($retry = 0; $retry -lt 20; $retry++) {
        try {
            MoveEntry $src $dst
            return
        } catch {
            $lastErr = $_
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $script:FailReason) {
        $held = @(LockedTargets @(Get-ChildItem -LiteralPath $src -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }) 1)
        if ($held.Count -gt 0) { $script:FailReason = InUseReason $held[0] }
    }
    throw ("cannot move " + $src + " to " + $dst + ": " + $lastErr.Exception.Message)
}

# Put the entries of $fromDir in place of the app's own entries, which are moved to $asideDir.
# On any failure, everything already moved is moved back and the error is rethrown;
# nothing of the installed version is ever deleted before the new one is fully in place.
function SwapIn($fromDir, $asideDir) {
    if (Test-Path -LiteralPath $asideDir) {
        Remove-Item -LiteralPath $asideDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $asideDir -Force | Out-Null
    $out = New-Object System.Collections.Generic.List[string]
    $in = New-Object System.Collections.Generic.List[string]
    try {
        foreach ($item in @(Get-ChildItem -LiteralPath $AppDir -Force)) {
            if (ShouldPreserve $item.Name) { continue }
            MoveWithRetry $item.FullName (Join-Path $asideDir $item.Name)
            $out.Add($item.Name)
        }
        foreach ($item in @(Get-ChildItem -LiteralPath $fromDir -Force)) {
            if (ShouldPreserve $item.Name) { continue }
            MoveWithRetry $item.FullName (Join-Path $AppDir $item.Name)
            $in.Add($item.Name)
        }
    } catch {
        $err = $_
        Log ("swap step failed, putting the installed version back: " + $err.Exception.Message)
        $intact = $true
        for ($i = $in.Count - 1; $i -ge 0; $i--) {
            $n = $in[$i]
            try { MoveWithRetry (Join-Path $AppDir $n) (Join-Path $fromDir $n) }
            catch { $intact = $false; Log ("cannot move new " + $n + " back: " + $_.Exception.Message) }
        }
        for ($i = $out.Count - 1; $i -ge 0; $i--) {
            $n = $out[$i]
            try { MoveWithRetry (Join-Path $asideDir $n) (Join-Path $AppDir $n) }
            catch { $intact = $false; Log ("cannot put " + $n + " back: " + $_.Exception.Message) }
        }
        if ($intact) {
            Remove-Item -LiteralPath $asideDir -Recurse -Force -ErrorAction SilentlyContinue
            Log "installed version left as it was"
        } else {
            Log ("installed files kept in " + $asideDir + "; not deleted")
        }
        throw $err
    }
}

# Only the uninstall entry registered for this install folder: another copy of the app
# (portable folder, second install) must not rewrite the version shown for the registered one.
function UpdateRegistryVersion($ver) {
    if (-not $ver) { return }
    try {
        $regPath = $UninstallKey
        if (Test-Path -LiteralPath $regPath) {
            $loc = [string](Get-ItemProperty -LiteralPath $regPath).InstallLocation
            $mine = [System.IO.Path]::GetFullPath($AppDir).TrimEnd('\')
            if (-not $loc -or -not [string]::Equals([System.IO.Path]::GetFullPath($loc).TrimEnd('\'), $mine, [System.StringComparison]::OrdinalIgnoreCase)) {
                Log ("registry entry is for " + $loc + ", not updated")
                return
            }
            Set-ItemProperty -LiteralPath $regPath -Name "DisplayVersion" -Value $ver -ErrorAction SilentlyContinue
            Set-ItemProperty -LiteralPath $regPath -Name "DisplayName" -Value ("Houdini Agent " + $ver) -ErrorAction SilentlyContinue
            Log ("updated HKCU DisplayVersion=" + $ver)
        }
    } catch {
        Log ("registry update skipped: " + $_.Exception.Message)
    }
}

# Install files another program still has open (UE holding a plugin DLL, antivirus, an editor).
# Checked before anything is touched, for up to ~10 s, so a patch never stops halfway.
function LockedTargets($paths, $tries = 20) {
    $locked = @($paths)
    for ($retry = 0; $retry -lt $tries -and $locked.Count -gt 0; $retry++) {
        if ($retry -gt 0) { Start-Sleep -Milliseconds 500 }
        $locked = @($locked | Where-Object {
            try {
                $fs = [System.IO.File]::Open($_, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Write, [System.IO.FileShare]'ReadWrite, Delete')
                $fs.Close()
                $false
            } catch { $true }
        })
    }
    $locked
}

# Names of the programs that have $path open, asked from Windows' Restart Manager (any open handle,
# not only loaded DLLs); empty when it cannot be told.
function HolderNames($path) {
    try {
        if (-not ("HA.Holders" -as [type])) {
            Add-Type -TypeDefinition @"
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
namespace HA { public static class Holders {
    [StructLayout(LayoutKind.Sequential)] struct UP { public int pid; public System.Runtime.InteropServices.ComTypes.FILETIME t; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] struct PI { public UP p;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string app;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string svc;
        public int type; public uint status; public uint session; [MarshalAs(UnmanagedType.Bool)] public bool restartable; }
    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)] static extern int RmStartSession(out uint h, int f, StringBuilder key);
    [DllImport("rstrtmgr.dll")] static extern int RmEndSession(uint h);
    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)] static extern int RmRegisterResources(uint h, uint n, string[] files, uint a, IntPtr b, uint c, string[] d);
    [DllImport("rstrtmgr.dll")] static extern int RmGetList(uint h, out uint need, ref uint n, [In, Out] PI[] list, ref uint why);
    public static int[] Pids(string path) {
        uint h; var r = new List<int>();
        if (RmStartSession(out h, 0, new StringBuilder(64)) != 0) return r.ToArray();
        try {
            if (RmRegisterResources(h, 1, new[] { path }, 0, IntPtr.Zero, 0, null) != 0) return r.ToArray();
            uint n = 32, need, why = 0; var list = new PI[n];
            if (RmGetList(h, out need, ref n, list, ref why) == 0) for (int i = 0; i < n; i++) r.Add(list[i].p.pid);
        } finally { RmEndSession(h); }
        return r.ToArray();
    } } }
"@
        }
        $names = @([HA.Holders]::Pids($path) | Where-Object { $_ -ne $PID } | ForEach-Object {
            $p = Get-Process -Id $_ -ErrorAction SilentlyContinue
            if ($p) { $p.ProcessName + ".exe (PID " + $_ + ")" }
        } | Sort-Object -Unique)
        return ($names -join ", ")
    } catch {
        Log ("holder lookup failed: " + $_.Exception.Message)
        return ""
    }
}

# What to tell the user when an install file is in use: which file, and who has it.
function InUseReason($path) {
    $holders = HolderNames $path
    $who = if ($holders) { $holders } else { "其它程序（查不到是哪个，常见的是杀毒软件或正在运行的 Houdini / Unreal）" }
    "文件被占用：" + $path + "。占用它的程序：" + $who + "。安装目录没有改动，关掉这个程序后重试。"
}

function NoAccessReason($path, $said) {
    "没有权限写入 " + $path + "。可能是杀毒软件或「受控制的文件夹访问」拦住了，也可能是这个文件夹的权限被改过。（系统报错：" + $said + "）"
}

# Why Setup did not install, taken from its own log.
function SetupFailReason($log) {
    $lines = @()
    if ($log -and (Test-Path -LiteralPath $log)) { $lines = @(Get-Content -LiteralPath $log -Encoding UTF8) }
    if ($lines.Count -eq 0) {
        return "安装程序没有留下日志就退出了，可能被杀毒软件拦截。把安装目录和安装包加入信任后重试。"
    }
    $blocked = $lines | Where-Object { $_ -match 'HA_BLOCKED \d+: ' } | Select-Object -Last 1
    if ($blocked -and $blocked -match 'HA_BLOCKED (\d+): (.+)$') {
        $code = [int]$Matches[1]
        $file = $Matches[2].Trim()
        if ($code -eq 5) { return NoAccessReason $file "错误 5，拒绝访问" }
        return InUseReason $file
    }
    # A suppressed error box: the lines after it, without a time stamp, are its text; the first one is the file.
    $text = New-Object System.Collections.Generic.List[string]
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        if ($lines[$i] -match 'suppressed message box') {
            $inline = ($lines[$i] -replace '^.*suppressed message box[^:]*:', '').Trim()
            if ($inline) { $text.Add($inline) }
            for ($k = $i + 1; $k -lt $lines.Count -and $lines[$k] -notmatch '^\d{4}-\d\d-\d\d '; $k++) {
                if ($lines[$k].Trim()) { $text.Add($lines[$k].Trim()) }
            }
            break
        }
    }
    if ($text.Count -eq 0) {
        $tail = @($lines | Where-Object { $_.Trim() } | Select-Object -Last 4 | ForEach-Object { ($_ -replace '^\S+ \S+\s+', '').Trim() })
        return "安装程序中途退出，日志最后几行：" + ($tail -join " / ")
    }
    $file = $text[0]
    $said = ($text -join " ")
    if ($said -match '\b32\b|\b33\b') { return InUseReason $file }
    if ($said -match '\b112\b') { return "磁盘空间不够，写不下 " + $file + "。清理出空间后重试。（系统报错：" + $said + "）" }
    if ($said -match '\b5\b|denied|拒绝') {
        return NoAccessReason $file $said
    }
    "安装程序报错：" + $said
}

$script:FailReason = ""

function WriteFailed($reason) {
    if (-not $FailedFile -or -not $ToVer) { return }
    try {
        $obj = @{ version = $ToVer; reason = $reason; from_version = $FromVer; mode = $Mode; setup_log = $SetupLog; time = [int][double]::Parse((Get-Date -UFormat %s)) }
        [System.IO.File]::WriteAllText($FailedFile, ($obj | ConvertTo-Json -Compress), (New-Object System.Text.UTF8Encoding $false))
    } catch {
        Log ("write failed record error: " + $_.Exception.Message)
    }
}

function WriteVerifyMeta($bakPath) {
    if (-not $VerifyFile -or -not $bakPath) { return }
    try {
        $obj = @{
            from_version = $FromVer
            to_version   = $ToVer
            mode         = $Mode
            app_dir      = $AppDir
            rollback_dir = $bakPath
            attempts     = 0
            timestamp    = [int][double]::Parse((Get-Date -UFormat %s))
        }
        $json = $obj | ConvertTo-Json -Compress
        Set-Content -LiteralPath $VerifyFile -Value $json -Encoding UTF8
    } catch {
        Log ("write verify meta failed: " + $_.Exception.Message)
    }
}

Log ("start mode=" + $Mode + " wait_pid=" + $WaitPid + " app=" + $AppDir + " staged=" + $StagedDir + " relaunch=" + $Relaunch)

# While this file exists, a reopened app exits at once and asks (RelaunchFile) to be started afterwards
if ($LockFile) {
    try {
        $lockParent = Split-Path -Parent $LockFile
        if ($lockParent -and -not (Test-Path -LiteralPath $lockParent)) {
            New-Item -ItemType Directory -Path $lockParent -Force | Out-Null
        }
        Set-Content -LiteralPath $LockFile -Value @($PID.ToString(), $AppDir) -Encoding UTF8
    } catch {}
}

$bakDir = Join-Path $AppDir "_update_bak"
$newDir = Join-Path $AppDir "_update_new"
$swapped = $false

try {
  if ($Mode -eq "installer") {
    # Setup (started by the app, elevated when the folder needs it) replaces the files; wait for it and check.
    # Setup itself waits for the app to exit. The lock's time is kept fresh: a stale lock counts as abandoned.
    $started = Get-Date
    while ($SetupPid -gt 0 -and (Get-Process -Id $SetupPid -ErrorAction SilentlyContinue) -and ((Get-Date) - $started).TotalMinutes -lt 20) {
        try { [System.IO.File]::SetLastWriteTime($LockFile, (Get-Date)) } catch {}
        Start-Sleep -Milliseconds 500
    }
    $verFile = Join-Path $AppDir "_internal\VERSION"
    $now = if (Test-Path -LiteralPath $verFile) { ([string](Get-Content -LiteralPath $verFile -Raw)).Trim() } else { "" }
    Log ("setup #" + $SetupPid + " ended, installed version is " + $now)
    if ($now -ne $ToVer) {
        $script:FailReason = SetupFailReason $SetupLog
        throw ("setup did not install " + $ToVer + ": " + $script:FailReason)
    }
    if ($MetaFile) { Remove-Item -LiteralPath $MetaFile -Force -ErrorAction SilentlyContinue }
    if ($StagedDir) { Remove-Item -LiteralPath $StagedDir -Force -ErrorAction SilentlyContinue }
    $swapped = $true
    Log "setup succeeded"
  } else {
    # 1. Wait for the old app and every other process started from the install folder (up to 2 min,
    # or 20 s after the user has asked for the app again)
    $started = Get-Date
    while (((Get-Date) - $started).TotalSeconds -lt 120) {
        if ($RelaunchFile -and (Test-Path -LiteralPath $RelaunchFile) -and
            ((Get-Date) - [System.IO.File]::GetLastWriteTime($RelaunchFile)).TotalSeconds -ge 20) { break }
        $alive = ($WaitPid -gt 0) -and (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue)
        if (-not $alive -and @(AppProcs).Count -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    Start-Sleep -Milliseconds 350

    if (-not (Test-Path -LiteralPath $StagedDir)) {
        throw ("StagedDir not found: " + $StagedDir)
    }
    $busy = @(AppProcs)
    if ($busy.Count -gt 0) {
        # Nothing has been touched yet; the staged update stays and is tried again next time.
        $script:FailReason = "安装目录里还有程序在运行：" + (($busy | ForEach-Object { $_.Name + " (PID " + $_.ProcessId + ")" }) -join ", ") + "。安装目录没有改动，关掉它后重试。"
        throw ("still running from the install folder: " + (($busy | ForEach-Object { $_.Name + " #" + $_.ProcessId }) -join ", "))
    }

    if ($Mode -eq "patch") {
        # Delta patch mode (~1.5 MB business files): per-file backup & overwrite.
        # Avoids renaming _internal/ so running Houdini holding bridge_payload cwd never blocks update!
        $rbPath = if ($RollbackDir) { $RollbackDir } else { $bakDir }
        if (Test-Path -LiteralPath $rbPath) {
            Remove-Item -LiteralPath $rbPath -Recurse -Force -ErrorAction SilentlyContinue
        }
        New-Item -ItemType Directory -Path $rbPath -Force | Out-Null

        $stagedNorm = (Resolve-Path -LiteralPath $StagedDir).Path.TrimEnd('\', '/')
        $files = Get-ChildItem -LiteralPath $stagedNorm -Recurse -File -Force
        $existing = @($files | ForEach-Object {
            Join-Path $AppDir $_.FullName.Substring($stagedNorm.Length).TrimStart('\', '/')
        } | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })
        $locked = @(LockedTargets $existing)
        if ($locked.Count -gt 0) {
            $first = $locked[0]
            $script:FailReason = InUseReason $first
            if ($locked.Count -gt 1) { $script:FailReason += "（共 " + $locked.Count + " 个文件被占用，其余见日志）" }
            Log ("in use, nothing changed: " + ($locked -join "; "))
            throw ("files in use: " + $locked.Count)
        }
        $written = New-Object System.Collections.Generic.List[string]
        $created = New-Object System.Collections.Generic.List[string]
        foreach ($f in $files) {
            $rel = $f.FullName.Substring($stagedNorm.Length).TrimStart('\', '/')
            $dstFile = Join-Path $AppDir $rel
            $dstParent = Split-Path -Parent $dstFile
            if ($dstParent -and -not (Test-Path -LiteralPath $dstParent)) {
                New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
            }
            if (Test-Path -LiteralPath $dstFile) {
                $rbFile = Join-Path $rbPath $rel
                $rbParent = Split-Path -Parent $rbFile
                if ($rbParent -and -not (Test-Path -LiteralPath $rbParent)) {
                    New-Item -ItemType Directory -Path $rbParent -Force | Out-Null
                }
                Copy-Item -LiteralPath $dstFile -Destination $rbFile -Force
                $written.Add($rel)
            } else {
                $created.Add($rel)
            }
            $ok = $false
            $lastErr = $null
            for ($retry = 0; $retry -lt 15; $retry++) {
                try {
                    Copy-Item -LiteralPath $f.FullName -Destination $dstFile -Force
                    $ok = $true
                    break
                } catch {
                    $lastErr = $_
                    Start-Sleep -Milliseconds 250
                }
            }
            if (-not $ok) { throw $lastErr }
        }

        Remove-Item -LiteralPath $StagedDir -Recurse -Force -ErrorAction SilentlyContinue
        if ($MetaFile -and (Test-Path -LiteralPath $MetaFile)) {
            Remove-Item -LiteralPath $MetaFile -Force -ErrorAction SilentlyContinue
        }
        WriteVerifyMeta $rbPath
        UpdateRegistryVersion $ToVer
        $swapped = $true
        Log ("patch succeeded (" + $files.Count + " files)")
    } elseif ($Mode -eq "restore") {
        # The new version failed to start twice in a row: put the previous one (kept in $StagedDir) back.
        $failedDir = Join-Path $AppDir "_update_failed"
        SwapIn $StagedDir $failedDir
        Remove-Item -LiteralPath $failedDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $StagedDir -Recurse -Force -ErrorAction SilentlyContinue
        if ($VerifyFile -and (Test-Path -LiteralPath $VerifyFile)) {
            Remove-Item -LiteralPath $VerifyFile -Force -ErrorAction SilentlyContinue
        }
        UpdateRegistryVersion $ToVer
        $swapped = $true
        Log ("restored " + $ToVer)
    } else {
        # Full swap: pre-copy to _update_new when the staged copy is on another drive (C:\ -> D:\)
        $srcRoot = [System.IO.Path]::GetPathRoot($StagedDir).ToUpperInvariant()
        $dstRoot = [System.IO.Path]::GetPathRoot($AppDir).ToUpperInvariant()
        $swapSrc = $StagedDir
        if ($srcRoot -ne $dstRoot) {
            Log ("cross-volume detected (" + $srcRoot + " -> " + $dstRoot + "), pre-copying to _update_new")
            if (Test-Path -LiteralPath $newDir) {
                Remove-Item -LiteralPath $newDir -Recurse -Force
            }
            New-Item -ItemType Directory -Path $newDir -Force | Out-Null
            foreach ($item in (Get-ChildItem -LiteralPath $StagedDir -Force)) {
                if (ShouldPreserve $item.Name) { continue }
                Copy-Item -LiteralPath $item.FullName -Destination (Join-Path $newDir $item.Name) -Recurse -Force
            }
            $swapSrc = $newDir
        }

        SwapIn $swapSrc $bakDir

        Remove-Item -LiteralPath $newDir -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $StagedDir -Recurse -Force -ErrorAction SilentlyContinue
        if ($MetaFile -and (Test-Path -LiteralPath $MetaFile)) {
            Remove-Item -LiteralPath $MetaFile -Force -ErrorAction SilentlyContinue
        }
        if ($VerifyFile) {
            # Keep _update_bak until the new version boots cleanly (mark_update_healthy cleans it)
            WriteVerifyMeta $bakDir
        } else {
            Remove-Item -LiteralPath $bakDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        UpdateRegistryVersion $ToVer
        $swapped = $true
        Log "swap succeeded"
    }
  }
} catch {
    $err = $_.Exception.Message
    Log ("update failed: " + $err)
    if (-not $script:FailReason) {
        $script:FailReason = "替换文件时出错，已保持原来的版本。（系统报错：" + $err + "）"
    }
    try {
        if ($Mode -eq "patch" -and $written) {
            # Put back only what this run overwrote; one file failing must not stop the rest.
            $rbPath = if ($RollbackDir) { $RollbackDir } else { $bakDir }
            $bad = 0
            foreach ($rel in $written) {
                try { Copy-Item -LiteralPath (Join-Path $rbPath $rel) -Destination (Join-Path $AppDir $rel) -Force }
                catch { $bad++; Log ("cannot restore " + $rel + ": " + $_.Exception.Message) }
            }
            foreach ($rel in $created) {
                Remove-Item -LiteralPath (Join-Path $AppDir $rel) -Force -ErrorAction SilentlyContinue
            }
            if ($bad -eq 0) {
                Remove-Item -LiteralPath $rbPath -Recurse -Force -ErrorAction SilentlyContinue
                Log "patch rolled back"
            } else {
                Log ("patch rolled back except " + $bad + " files; originals kept in " + $rbPath)
            }
        } elseif ($Mode -eq "swap" -and (Test-Path -LiteralPath $newDir)) {
            # Only the pre-copied new version; SwapIn already put the installed version back.
            Remove-Item -LiteralPath $newDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    } catch {
        Log ("rollback error: " + $_.Exception.Message)
    }
    # The relaunched app shows this on the update card instead of offering the same restart again.
    if ($Mode -ne "restore") { WriteFailed $script:FailReason }
} finally {
    # An app starting right now may have the lock open for reading: retry, it must be gone before
    # the relaunch request is checked below.
    for ($retry = 0; $retry -lt 50 -and $LockFile -and (Test-Path -LiteralPath $LockFile); $retry++) {
        if ($retry -gt 0) { Start-Sleep -Milliseconds 100 }
        Remove-Item -LiteralPath $LockFile -Force -ErrorAction SilentlyContinue
    }
}

# A full swap replaces Houdini Agent.exe at the same path; Explorer keeps showing the cached icon
# of the old exe on the taskbar and shortcuts until it is told to refresh.
if ($swapped -and $Mode -ne "patch") {
    try {
        # SHCNE_ASSOCCHANGED: same notification Inno Setup sends with ChangesAssociations=yes
        Add-Type -Namespace HA -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int eventId, uint flags, IntPtr item1, IntPtr item2);'
        [HA.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
        Log "icon cache refreshed"
    } catch {
        Log ("icon refresh error: " + $_.Exception.Message)
    }
}

# The user opened the app while this script was running; that process has exited and counts on us.
# Checked after the lock is gone: renaming decides which side takes the request (see hand_over_to_updater).
$asked = $false
if ($RelaunchFile -and (Test-Path -LiteralPath $RelaunchFile)) {
    try {
        $taken = $RelaunchFile + "." + $PID
        [System.IO.File]::Move($RelaunchFile, $taken)
        $asked = $true
        Remove-Item -LiteralPath $taken -Force -ErrorAction SilentlyContinue
    } catch {
        Log ("relaunch request not taken: " + $_.Exception.Message)
    }
}

# A failed restore must not relaunch by itself: the broken version would start, fail and restore again.
if ($asked -or ($Relaunch -eq 1 -and ($Mode -ne "restore" -or $swapped))) {
    $exe = Join-Path $AppDir "Houdini Agent.exe"
    if (Test-Path -LiteralPath $exe) {
        Log ("relaunching " + $exe)
        try {
            Start-Process -FilePath $exe -WorkingDirectory $AppDir
        } catch {
            Log ("relaunch error: " + $_.Exception.Message)
        }
    } else {
        Log ("relaunch skipped, exe missing: " + $exe)
    }
}
"""


def _launch_swap_helper(staged_dir, relaunch=True, mode="swap", to_version="", setup_pid=0, setup_log=""):
    """拉起完全隐藏的后台 PowerShell 脚本：等当前进程退出 → 秒级替换/补丁 → 按需自动重启。

    注意：Windows 上 CREATE_NO_WINDOW 与 DETACHED_PROCESS 互斥，同时传入会导致
    powershell.exe 直接以 0 退出且不执行任何脚本行！因此仅用
    CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP，并重定向标准流到 DEVNULL。
    """
    import subprocess
    udir = _updates_dir()
    udir.mkdir(parents=True, exist_ok=True)
    script = udir / "apply_update.ps1"
    script.write_text(_SWAP_SCRIPT_TEMPLATE, encoding="utf-8-sig")
    log_file = _user_state_dir() / "update_apply.log"
    _relaunch_request_file().unlink(missing_ok=True)
    cmd = [
        "powershell.exe", "-NoProfile", "-NonInteractive",
        "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
        "-File", str(script),
        "-WaitPid", str(os.getpid()),
        "-AppDir", str(app_install_dir()),
        "-StagedDir", str(staged_dir),
        "-MetaFile", str(_staged_meta_file()),
        "-Relaunch", "1" if relaunch else "0",
        "-LogFile", str(log_file),
        "-Mode", str(mode or "swap"),
        "-LockFile", str(_apply_lock_file()),
        "-VerifyFile", str(_pending_verify_file()),
        "-RollbackDir", str(_rollback_dir()),
        "-FromVer", str(get_local_version()),
        "-ToVer", str(to_version or ""),
        "-FailedFile", str(_failed_file()),
        "-RelaunchFile", str(_relaunch_request_file()),
        "-SetupPid", str(setup_pid),
        "-SetupLog", str(setup_log),
    ]
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=flags,
    )
    try:
        # PowerShell 启动要一两秒，脚本自己写锁之前就先占上；它要等本进程退出才动文件，不会先结束
        _apply_lock_file().write_text("%d\n%s\n" % (proc.pid, app_install_dir()), encoding="utf-8")
    except OSError:
        pass
    return proc


def apply_staged_update(staged=None, relaunch=True) -> dict:
    """应用已暂存的更新。
    - mode='patch': ~1.5 MB 业务层增量补丁，逐文件备份并覆盖（Houdini 开着也不冲突）；
    - mode='swap': 全量预解压替换（跨盘先预拷贝再同盘原子换）；
    - mode='installer': 静默运行安装程序（安装目录不可写时先弹管理员授权），后台脚本等它结束、核对版本、
      记下失败原因并重新打开应用。会一直阻塞到用户处理完授权窗口，界面要放在后台线程里调。"""
    st = staged if staged is not None else get_staged_update()
    if not isinstance(st, dict):
        return {"started": False, "error": "没有已就绪的暂存更新"}
    mode = st.get("mode")
    if mode in ("patch", "swap"):
        _launch_swap_helper(st["staged_dir"], relaunch=relaunch, mode=mode, to_version=st.get("version") or "")
        return {"started": True, "mode": mode}
    if mode == "installer":
        log = _setup_log_file()
        log.unlink(missing_ok=True)            # 失败原因从日志里读，不能读到上一次的
        try:
            pid = launch_installer(st["path"], log, elevate=not is_dir_writable(app_install_dir()))
        except OSError as e:
            return {"started": False, "mode": mode, "error": _installer_launch_error(e)}
        _launch_swap_helper(st["path"], relaunch=relaunch, mode=mode, to_version=st.get("version") or "",
                            setup_pid=pid, setup_log=log)
        return {"started": True, "mode": mode}
    return {"started": False, "error": "未知暂存模式: %s" % mode}


# ==========================================================
# 启动期互斥等待 + 健康检查自动回滚（防止刚关又秒开撞车或新版闪退）
# ==========================================================

def _process_started(pid: int) -> float:
    """进程的启动时刻（Unix 秒）；已退出、不存在或查不到时为 0。
    进程号会被系统重新分配，进程号加启动时刻才认得准同一个进程。只有 Windows 有更新脚本。"""
    if os.name != "nt" or pid <= 0:
        return 0.0
    import ctypes
    from ctypes import wintypes as wt
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wt.HANDLE
    k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
    k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    k.CloseHandle.argtypes = [wt.HANDLE]
    h = k.OpenProcess(0x1000 | 0x00100000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    if not h:
        return 0.0
    try:
        times = [wt.FILETIME() for _ in range(4)]
        if k.WaitForSingleObject(h, 0) == 0 or not k.GetProcessTimes(h, *map(ctypes.byref, times)):
            return 0.0                                      # 已退出，只是句柄还被别人开着
        ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return ticks / 1e7 - 11644473600.0
    finally:
        k.CloseHandle(h)


# 替换脚本最多等 2 分钟再搬文件；锁比这更旧说明脚本卡死了，不再让它挡住启动
_LOCK_MAX_AGE = 300


def _swap_state() -> str:
    """后台替换脚本的状态："ours" 正在替换本安装目录；"unknown" 在跑、但看不出替换的是哪个目录；
    "" 没有脚本在跑（顺手清掉残留的锁），或替换的是另一份安装，与本进程无关。"""
    lock = _apply_lock_file()
    try:
        written = lock.stat().st_mtime
    except OSError:
        return ""
    age = time.time() - written
    try:
        pid, _, folder = lock.read_text(encoding="utf-8-sig").strip().partition("\n")
        started = _process_started(int(pid))
    except (OSError, ValueError):
        return "unknown" if age < 5 else ""        # 脚本正在写锁 / 删锁
    # 写锁之后才启动的进程不是脚本：脚本已经死了，进程号被别的程序用上
    if not started or started > written + 2 or age > _LOCK_MAX_AGE:
        try:
            lock.unlink()
        except OSError:
            pass
        return ""
    if not folder.strip():
        return "unknown"
    same = os.path.normcase(os.path.abspath(folder.strip())) == os.path.normcase(os.path.abspath(app_install_dir()))
    return "ours" if same else ""


def hand_over_to_updater() -> bool:
    """应用启动时最先调用：后台脚本正在替换本安装目录，就登记「替换完打开应用」并返回 True，
    调用方应立刻退出（留着会占住文件，还可能加载到新旧混杂的代码）。返回 False 时正常启动。

    登记之后锁还在，脚本删锁后一定会看到登记；锁已经没了，就看谁先把登记改名拿走——
    两边必有且只有一边负责打开应用。"""
    if _swap_state() != "ours":
        return False
    req = _relaunch_request_file()
    taken = req.with_name("%s.%d" % (req.name, os.getpid()))
    try:
        req.write_text("", encoding="utf-8")
        if _swap_state() == "ours":
            return True
        os.replace(req, taken)
        taken.unlink(missing_ok=True)
        return False
    except FileNotFoundError:
        return True            # 脚本已经拿走登记，由它打开应用
    except OSError:
        return False


def wait_for_pending_update(timeout: float = 15.0) -> bool:
    """后台替换脚本还在运行时最多等 timeout 秒（hand_over_to_updater 没能交给它的情况）。
    返回 True 表示确实等待过。"""
    deadline = time.monotonic() + float(timeout)
    waited = False
    while _swap_state() and time.monotonic() < deadline:
        waited = True
        time.sleep(0.2)
    return waited


def check_startup_health(max_failures: int = 2) -> dict:
    """启动健康检查：
    - 刚完成静默升级后，pending_verify.json 会记录 attempts。
    - 正常情况下主窗口启动 5 秒后会调用 mark_update_healthy() 清掉它和备份；
    - 上一次启动的进程还活着（用户连点了几次图标）时不计数；5 秒内正常关闭由 clear_startup_attempts() 清零；
    - 如果新版连续 max_failures 次在到达健康状态前闪退，自动从 rollback_dir 恢复上一版本！"""
    vf = _pending_verify_file()
    if not vf.is_file():
        return {"pending": False, "rolled_back": False}
    try:
        meta = json.loads(vf.read_text(encoding="utf-8-sig"))
    except Exception:
        try:
            vf.unlink()
        except OSError:
            pass
        return {"pending": False, "rolled_back": False}
    if not isinstance(meta, dict):
        return {"pending": False, "rolled_back": False}

    attempts = int(meta.get("attempts") or 0)
    last = float(meta.get("started") or 0)
    if last and abs(_process_started(int(meta.get("pid") or 0)) - last) < 1:
        return {"pending": True, "rolled_back": False, "attempts": attempts,
                "from_version": str(meta.get("from_version") or ""), "to_version": str(meta.get("to_version") or "")}
    attempts += 1
    from_ver = str(meta.get("from_version") or "")
    to_ver = str(meta.get("to_version") or "")
    rb_dir = Path(str(meta.get("rollback_dir") or ""))
    app_dir = Path(str(meta.get("app_dir") or app_install_dir()))
    mode = str(meta.get("mode") or "swap")

    if attempts > max_failures and rb_dir.is_dir():
        # 新版连续多次未能健康启动 → 自动回滚
        if mode != "patch":
            # 全量替换的回滚要换掉正在运行的 exe 和 _internal，只能交给后台脚本在本进程退出后做；
            # 脚本换回成功后重新拉起旧版，失败则原样保留（下次启动再试）。
            _launch_swap_helper(rb_dir, relaunch=True, mode="restore", to_version=from_ver)
            record_update_failed(to_ver, "新版本连续 %d 次没能正常启动，正在退回 %s" % (max_failures, from_ver))
            return {"pending": False, "rolled_back": True, "restarting": True,
                    "from_version": from_ver, "to_version": to_ver}
        ok = False
        try:
            for dp, _, fns in os.walk(rb_dir):
                for fn in fns:
                    src = Path(dp) / fn
                    rel = src.relative_to(rb_dir)
                    dst = app_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(src), str(dst))
            ok = True
        except Exception:
            ok = False
        try:
            vf.unlink()
        except OSError:
            pass
        try:
            if rb_dir.is_dir():
                shutil.rmtree(rb_dir, ignore_errors=True)
        except OSError:
            pass
        if ok:
            record_update_failed(to_ver, "新版本连续 %d 次没能正常启动，已退回 %s" % (max_failures, from_ver))
        return {
            "pending": False,
            "rolled_back": ok,
            "from_version": from_ver,
            "to_version": to_ver,
        }

    meta.update(attempts=attempts, pid=os.getpid(), started=_process_started(os.getpid()))
    try:
        vf.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return {"pending": True, "rolled_back": False, "attempts": attempts,
            "from_version": from_ver, "to_version": to_ver}


def clear_startup_attempts() -> None:
    """应用正常退出后调用：本次启动没有闪退，连续失败次数清零（备份留着，等运行满 5 秒再确认）。"""
    vf = _pending_verify_file()
    try:
        meta = json.loads(vf.read_text(encoding="utf-8-sig"))
        if meta.get("pid") != os.getpid():       # 没有计过数，或记录属于另一个进程 / 刚换上的新版本
            return
        meta.update(attempts=0, pid=0, started=0)
        vf.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, AttributeError):
        pass


def _drain_bak_user_data(bak: Path) -> bool:
    """删 _update_bak 前把其中旧版的 config/cache 并入用户数据目录；全部搬空才返回 True。"""
    if not any((bak / "_internal" / n).is_dir() for n in ("config", "cache")):
        return True
    try:
        from shared.common_utils import migrate_install_dir_data
        from houdini_agent.utils.app_dirs import data_root
        return migrate_install_dir_data(str(data_root()), str(bak.parent))
    except Exception:
        return False


def mark_update_healthy() -> bool:
    """新版主窗口健康运行数秒后调用：确认升级成功，清理 pending_verify.json 与回滚备份。"""
    vf = _pending_verify_file()
    if not vf.is_file():
        return False
    clear_update_failed()
    rb_dir = None
    try:
        meta = json.loads(vf.read_text(encoding="utf-8-sig"))
        if isinstance(meta, dict) and meta.get("rollback_dir"):
            rb_dir = Path(str(meta["rollback_dir"]))
    except Exception:
        pass
    try:
        vf.unlink()
    except OSError:
        pass
    bak = app_install_dir() / "_update_bak"
    if bak.is_dir() and not _drain_bak_user_data(bak):
        # 旧 config/cache 还有没搬走的：只删程序文件，留下数据下次启动再迁
        keep = {bak / "_internal", bak / "_internal" / "config", bak / "_internal" / "cache"}
        for child in [*bak.iterdir(), *(bak / "_internal").iterdir()]:
            if child in keep:
                continue
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink()
            except OSError:
                pass
        bak = None
    for d in (rb_dir, _rollback_dir(), bak):
        if d and d.is_dir():
            try:
                shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass
    return True


def _setup_log_file() -> Path:
    return _user_state_dir() / "update_setup.log"


def launch_installer(path, log_file, elevate: bool) -> int:
    """静默运行 Inno 安装程序，返回它的进程号。安装程序等本进程退出后才动文件（/WAITPID）。
    elevate=True 时由 Windows 弹管理员授权，用户处理完才返回；点「否」抛 OSError（winerror 1223）。"""
    import subprocess
    args = ["/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES", "/NORELAUNCH=1",
            "/WAITPID=%d" % os.getpid(), "/DIR=%s" % app_install_dir(), "/LOG=%s" % log_file]
    if not elevate:
        return subprocess.Popen([str(path)] + args, close_fds=True,
                                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)).pid
    return _run_elevated(str(path), subprocess.list2cmdline(args))


def _run_elevated(exe: str, params: str) -> int:
    import ctypes
    from ctypes import wintypes as wt

    class _Info(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                    ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                    ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetProcessId.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    info = _Info(cbSize=ctypes.sizeof(_Info), fMask=0x40 | 0x100 | 0x400,     # NOCLOSEPROCESS | NOASYNC | NO_UI（出错不弹系统提示框，否则一律变成「已取消」）
                 lpVerb="runas", lpFile=exe, lpParameters=params, nShow=0)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not info.hProcess:
        raise OSError("系统没有返回安装程序的进程")
    try:
        return int(kernel32.GetProcessId(info.hProcess))
    finally:
        kernel32.CloseHandle(info.hProcess)


def _installer_launch_error(e: OSError) -> str:
    """安装程序没能启动的原因，说清楚该怎么办。"""
    code = getattr(e, "winerror", None)
    if code == 1223:
        return ("Windows 的管理员授权窗口里选了「否」或关掉了窗口，更新没有开始。程序装在 %s，写这个文件夹要管理员授权，"
                "重试时选「是」。" % app_install_dir())
    if code in (1260, 4551):
        return "这台电脑的安全策略不允许运行安装程序（错误 %s），要找电脑的管理员放行。" % code
    if code in (225, 226):
        return "杀毒软件把安装包当成威胁拦下了（错误 %s）。把它加入信任后重试，或从官网重新下载安装包。" % code
    return "安装程序没能启动：%s" % e


def failure_report(reason: str = "", version: str = "") -> dict:
    """更新失败的详情，给界面展示和复制：原因、版本、安装位置、更新方式、日志位置和最近一次的日志。"""
    failed = failed_update() or {}
    st = get_staged_update() or {}
    app_dir = app_install_dir()
    log = _user_state_dir() / "update_apply.log"
    setup_log = _setup_log_file()
    mode = str(failed.get("mode") or st.get("mode") or "")

    def tail(path, start="", lines=60):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        if start:
            last = max((i for i, ln in enumerate(text) if start in ln), default=0)
            text = text[last:]
        return text[-lines:]

    writable = is_dir_writable(app_dir)
    parts = tail(log, start="start mode=")
    if mode == "installer":
        parts += ["", "[%s]" % setup_log.name] + tail(setup_log, lines=40)
    return {
        "reason": reason or str(failed.get("reason") or ""),
        "from_version": get_local_version(),
        "to_version": version or str(failed.get("version") or st.get("version") or ""),
        "app_dir": str(app_dir),
        "writable": writable,
        "mode": mode,
        "skipped": [str(x) for x in (st.get("skipped") or [])],
        "log_path": str(log),
        "log": "\n".join(parts).strip(),
    }
