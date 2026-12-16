# -*- coding: utf-8 -*-
"""文件写改与搜索工具（对齐 Claude Code 的 Write / Edit / Glob / Grep）。

- write_file : 写整个文件。目标已存在时必须先 read_file 过且读后未被外部改动。
- edit_file  : 精确字符串替换。old_string 必须唯一（或 replace_all=true）；
               同样要求先读后改。保留原文件编码（含 BOM）与换行风格（CRLF/LF）。
- glob_files : 按通配模式找文件（** 递归），按修改时间倒序。
- grep_files : 正则搜内容（files / content / count 三种输出），跳过二进制与大文件。

安全：拒写系统目录、Houdini 安装目录、本 App 安装目录；.hip/.hiplc/.hipnc/.hda/.otl
等二进制场景/资产文件禁止用文本工具写（用 save_hip / save_as_hda）。
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from houdini_agent.utils import textdiff

CRLF, LF = chr(13) + chr(10), chr(10)

# ---------------- 读状态（read-before-write 守卫） ----------------

_READ_STATE: Dict[str, int] = {}
_LOCK = threading.Lock()


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.expanduser(os.path.expandvars(p))))


def mark_read(path: str) -> None:
    """read_file 成功后调用：记录读取时的 mtime。"""
    try:
        n = _norm(path)
        with _LOCK:
            _READ_STATE[n] = os.stat(n).st_mtime_ns
    except Exception:
        pass


def _mark_written(path: str) -> None:
    mark_read(path)


def _check_fresh(path: str) -> Optional[str]:
    n = _norm(path)
    with _LOCK:
        seen = _READ_STATE.get(n)
    if seen is None:
        return ("修改已存在的文件前必须先用 read_file 读取它（确认当前内容，避免覆盖别人的改动）: %s" % path)
    try:
        now = os.stat(n).st_mtime_ns
    except Exception:
        return None
    if now != seen:
        return "文件在你读取后被修改过，请重新 read_file 后再改: %s" % path
    return None


# ---------------- 路径安全 ----------------

_BINARY_SCENE_EXT = {".hip", ".hiplc", ".hipnc", ".hda", ".hdalc", ".hdanc", ".otl", ".otllc",
                     ".otlnc", ".bgeo", ".sc", ".vdb", ".abc", ".usdc", ".exr", ".png", ".jpg",
                     ".jpeg", ".exe", ".dll", ".pyd", ".so"}


def _forbidden_roots() -> List[str]:
    roots = []
    for var in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "HFS"):
        v = os.environ.get(var)
        if v:
            roots.append(_norm(v))
    if sys.platform != "win32":
        roots += ["/bin", "/sbin", "/usr", "/etc", "/System", "/Library"]
    try:
        app_root = Path(sys.executable).parent if getattr(sys, "frozen", False) else None
        if app_root:
            roots.append(_norm(str(app_root)))
    except Exception:
        pass
    return roots


def _check_write_path(path: str) -> Optional[str]:
    if not path:
        return "缺少 path 参数"
    if not os.path.isabs(os.path.expanduser(os.path.expandvars(path))):
        return "path 必须是绝对路径: %s" % path
    n = _norm(path)
    ext = os.path.splitext(n)[1].lower()
    if ext in _BINARY_SCENE_EXT:
        return ("%s 是二进制/场景/资产文件，不能用文本工具写。保存场景用 save_hip，"
                "做 HDA 用 save_as_hda。" % ext)
    for root in _forbidden_roots():
        if n == root or n.startswith(root.rstrip("\\/") + os.sep):
            return "禁止写入受保护目录（系统 / Houdini 安装 / 本程序安装目录）: %s" % path
    return None


# ---------------- 编码 / 换行 ----------------

def _read_text_keep(path: str) -> Tuple[str, str, bool]:
    """返回 (text, encoding, had_bom)。text 统一为 \\n 换行由调用方处理。"""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8"), "utf-8", True
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16", False
    try:
        return raw.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        enc = "gbk" if sys.platform == "win32" else "latin-1"
        return raw.decode(enc, errors="strict"), enc, False


def _write_text_keep(path: str, text: str, encoding: str = "utf-8", bom: bool = False) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode(encoding)
    if bom and encoding == "utf-8":
        data = b"\xef\xbb\xbf" + data
    tmp = p.with_name(p.name + ".hagent.tmp")
    tmp.write_bytes(data)
    os.replace(str(tmp), str(p))


# ---------------- 工具实现 ----------------

def write_file(kw: dict) -> dict:
    path = str(kw.get("path") or "").strip()
    content = kw.get("content")
    if content is None:
        return {"success": False, "error": "缺少 content 参数"}
    err = _check_write_path(path)
    if err:
        return {"success": False, "error": err}
    path = os.path.abspath(os.path.expanduser(os.path.expandvars(path)))
    existed = os.path.exists(path)
    encoding, bom, crlf = "utf-8", False, False
    old = ""
    if existed:
        if os.path.isdir(path):
            return {"success": False, "error": "目标是目录: %s" % path}
        stale = _check_fresh(path)
        if stale:
            return {"success": False, "error": stale}
        try:
            old, encoding, bom = _read_text_keep(path)
            crlf = "\r\n" in old
        except Exception:
            encoding, bom = "utf-8", False
    text = str(content)
    if crlf and "\r\n" not in text:
        text = text.replace("\n", "\r\n")
    try:
        _write_text_keep(path, text, encoding, bom)
    except Exception as e:
        return {"success": False, "error": "写入失败: %s" % e}
    _mark_written(path)
    nlines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    return {"success": True, "result": "%s %s（%d 行，%d 字节）" % (
        "已覆盖" if existed else "已创建", path, nlines, len(text.encode(encoding, errors="replace"))),
            "_diff": {"path": path, "text": textdiff.unified(old.replace(CRLF, LF), text.replace(CRLF, LF))}}


def edit_file(kw: dict) -> dict:
    path = str(kw.get("path") or "").strip()
    old = kw.get("old_string")
    new = kw.get("new_string")
    replace_all = bool(kw.get("replace_all"))
    if old is None or new is None:
        return {"success": False, "error": "需要 old_string 与 new_string"}
    old, new = str(old), str(new)
    if old == new:
        return {"success": False, "error": "old_string 与 new_string 相同，无需修改"}
    err = _check_write_path(path)
    if err:
        return {"success": False, "error": err}
    path = os.path.abspath(os.path.expanduser(os.path.expandvars(path)))
    if not os.path.isfile(path):
        if old == "":
            return write_file({"path": path, "content": new})
        return {"success": False, "error": "文件不存在: %s（新建文件用 write_file）" % path}
    stale = _check_fresh(path)
    if stale:
        return {"success": False, "error": stale}
    try:
        text, encoding, bom = _read_text_keep(path)
    except Exception as e:
        return {"success": False, "error": "读取失败（非文本文件？）: %s" % e}
    crlf = "\r\n" in text
    body = text.replace("\r\n", "\n") if crlf else text
    o = old.replace("\r\n", "\n")
    nw = new.replace("\r\n", "\n")
    if o == "":
        return {"success": False, "error": "old_string 为空——要整体重写请用 write_file"}
    cnt = body.count(o)
    if cnt == 0:
        hint = ""
        stripped = o.strip()
        if stripped and stripped in body:
            hint = "（去掉首尾空白后能找到——检查缩进/空行是否与原文完全一致）"
        return {"success": False, "error": "old_string 在文件中找不到%s。请先 read_file 复制原文（不要带行号前缀）。" % hint}
    if cnt > 1 and not replace_all:
        return {"success": False, "error": "old_string 出现 %d 次，不唯一。请带上更多上下文使其唯一，或设置 replace_all=true。" % cnt}
    body2 = body.replace(o, nw) if replace_all else body.replace(o, nw, 1)
    if crlf:
        body2 = body2.replace("\n", "\r\n")
    try:
        _write_text_keep(path, body2, encoding, bom)
    except Exception as e:
        return {"success": False, "error": "写入失败: %s" % e}
    _mark_written(path)
    line_no = body[:body.find(o)].count("\n") + 1
    return {"success": True, "result": "已修改 %s：替换 %d 处（首处在第 %d 行）" % (
        path, cnt if replace_all else 1, line_no),
            "_diff": {"path": path, "text": textdiff.unified(body, body2.replace(CRLF, LF))}}


_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".svn", ".hg", "backup", ".venv", "venv"}


GLOB_TIME_BUDGET = 20.0      # 秒：大目录（整个盘、带缓存的工程）走不完时，返回已找到的部分


def _walk_match(root: str, pattern: str, limit: int, budget: float = GLOB_TIME_BUDGET):
    """返回 (匹配文件, 是否因超时没走完)。没有 ** 的模式只往下走它写明的层数（*/*.x 只看一层子目录）。"""
    pat = pattern.replace("\\", "/")
    out = []
    rx = _glob_to_regex(pat)
    if "/" not in pat:
        try:
            for e in os.scandir(root):
                if e.is_file() and rx.match(e.name):
                    out.append(e.path)
        except Exception:
            pass
        return out, False
    max_depth = None if "**" in pat else pat.count("/")
    deadline = time.time() + budget
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace("\\", "/")
        depth = 0 if rel_dir == "." else rel_dir.count("/") + 1
        if max_depth is not None and depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        if max_depth is None or depth == max_depth:
            for fn in filenames:
                rel = fn if rel_dir == "." else rel_dir + "/" + fn
                if rx.match(rel):
                    out.append(os.path.join(dirpath, fn))
                    if len(out) >= limit * 4:
                        return out, False
        if time.time() > deadline:
            return out, True
    return out, False


def _glob_to_regex(pat: str):
    return re.compile(_glob_source(pat) + r"\Z", re.IGNORECASE)


def _glob_source(pat: str) -> str:
    i, n, res = 0, len(pat), ""
    while i < n:
        c = pat[i]
        if c == "*":
            if i + 1 < n and pat[i + 1] == "*":
                i += 1
                if i + 1 < n and pat[i + 1] == "/":
                    i += 1
                    res += "(?:.*/)?"
                else:
                    res += ".*"
            else:
                res += "[^/]*"
        elif c == "?":
            res += "[^/]"
        elif c == "{":
            j = pat.find("}", i)
            if j > i:
                res += "(?:" + "|".join(_glob_source(x) for x in pat[i + 1:j].split(",")) + ")"
                i = j
            else:
                res += re.escape(c)
        elif c == "[" and pat.find("]", i + 2) > 0:
            j = pat.find("]", i + 2)
            body = pat[i + 1:j].replace("\\", r"\\")
            res += "[" + ("^" + body[1:] if body[0] in "!^" else body) + "]"
            i = j
        else:
            res += re.escape(c)
        i += 1
    return res


def glob_files(kw: dict) -> dict:
    pattern = str(kw.get("pattern") or "").strip()
    root = str(kw.get("path") or "").strip()
    if not pattern:
        return {"success": False, "error": "缺少 pattern 参数"}
    if not root:
        return {"success": False, "error": "缺少 path（搜索根目录，绝对路径）"}
    root = os.path.expanduser(os.path.expandvars(root))
    if not os.path.isdir(root):
        return {"success": False, "error": "目录不存在: %s" % root}
    limit = max(1, min(int(kw.get("limit") or 200), 1000))
    t0 = time.time()
    files, cut = _walk_match(root, pattern, limit)
    try:
        files.sort(key=lambda f: os.path.getmtime(f), reverse=True)
    except Exception:
        pass
    total = len(files)
    files = files[:limit]
    partial = ("\n…目录太大，%.0f 秒内没走完，结果不完整。换更具体的根目录，或去掉 **、写明层数（如 */*.uproject 只看一层）。"
               % GLOB_TIME_BUDGET) if cut else ""
    if not files:
        return {"success": True, "result": "没有匹配 %s 的文件（根目录 %s）%s" % (pattern, root, partial)}
    body = "\n".join(files)
    more = "\n…(还有更多，缩小模式或提高 limit)" if total > limit else ""
    return {"success": True, "result": "%d 个文件（按修改时间倒序，%.1fs）:\n%s%s%s"
            % (len(files), time.time() - t0, body, more, partial)}


def _is_binary(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return b"\0" in f.read(4096)
    except Exception:
        return True


# str.splitlines 认的单字节行分隔符
_LINE_BREAKS = bytes.maketrans(b"\r\x0b\x0c\x1c\x1d\x1e", b"\n" * 6)


def _prefilter(files: List[str], pattern: str, flags: int, multiline: bool) -> List[str]:
    """多线程读字节、用字节正则先筛一遍，只留可能命中的文件（顺序不变）。
    整个 UE 引擎源码（4 万多个文件）约 3 秒；以前逐个解码再分行，30 秒内走不完。
    只排除肯定不命中的：正式匹配是逐行做的，所以这里 ^ / $ 按行算、各种行分隔符统一成 \\n；
    含环视或 \\A \\Z 的模式、非 ASCII 模式（文件可能是 GBK）不预筛；
    非 ASCII 文件按字节和按字符结果可能不同（. 、[^…] 和 \\w 一类只吃一个字节），模式里有这些就留给后面解码。"""
    if re.search(r"\(\?<?[=!]|\\[AZ]", pattern):
        return files
    try:
        rxb = re.compile(pattern.encode("ascii"), flags | re.MULTILINE | (re.DOTALL if multiline else 0))
    except (ValueError, re.error):
        return files
    bytewise = re.search(r"\.|\[\^|\\[ac-zA-Z]", re.sub(r"\\[^\w\s]", "", pattern)) is None

    def hit(fp):
        try:
            if os.path.getsize(fp) > 20 * 1024 * 1024:
                return False
            with open(fp, "rb") as fh:
                b = fh.read()
            if b"\0" in b[:4096]:
                return False
            if not multiline:
                b = b.translate(_LINE_BREAKS)
            return rxb.search(b) is not None or not (bytewise or b.isascii())
        except Exception:
            return False

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(16) as ex:
        keep = list(ex.map(hit, files, chunksize=64))
    return [f for f, k in zip(files, keep) if k]


def grep_files(kw: dict) -> dict:
    pattern = str(kw.get("pattern") or "")
    root = str(kw.get("path") or "").strip()
    if not pattern:
        return {"success": False, "error": "缺少 pattern 参数"}
    if not root:
        return {"success": False, "error": "缺少 path（文件或目录，绝对路径）"}
    root = os.path.expanduser(os.path.expandvars(root))
    flags = re.IGNORECASE if kw.get("ignore_case") else 0
    try:
        rx = re.compile(pattern, flags | (re.DOTALL | re.MULTILINE if kw.get("multiline") else 0))
    except re.error as e:
        return {"success": False, "error": "正则无效: %s" % e}
    mode = str(kw.get("output_mode") or "files")
    ctxn = max(0, min(int(kw.get("context") or 0), 10))
    limit = max(1, min(int(kw.get("limit") or 200), 2000))
    file_glob = str(kw.get("glob") or "").strip()

    if os.path.isfile(root):
        candidates = [root]
    elif os.path.isdir(root):
        g = file_glob or "*"
        if "/" not in g.replace("\\", "/"):
            g = "**/" + g           # 文件名过滤（*.py）作用于所有子目录
        candidates, _cut = _walk_match(root, g, 50000)      # 最多 20 万个文件（够整个 UE 引擎源码）
    else:
        return {"success": False, "error": "路径不存在: %s" % root}

    out_lines: List[str] = []
    matched_files = 0
    t0 = time.time()
    if len(candidates) > 1:
        candidates = _prefilter(candidates, pattern, flags, bool(kw.get("multiline")))
    for fp in candidates:
        if time.time() - t0 > 30:
            out_lines.append("…(搜索超过 30s 已中止，缩小 path 或加 glob)")
            break
        try:
            if os.path.getsize(fp) > 20 * 1024 * 1024 or _is_binary(fp):
                continue
            raw = Path(fp).read_bytes()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("gbk" if sys.platform == "win32" else "latin-1", errors="replace")
        except Exception:
            continue
        if kw.get("multiline"):
            hits = list(rx.finditer(text))
            if not hits:
                continue
            matched_files += 1
            if mode == "files":
                out_lines.append(fp)
            elif mode == "count":
                out_lines.append("%s:%d" % (fp, len(hits)))
            else:
                for m in hits[:20]:
                    ln = text[:m.start()].count("\n") + 1
                    out_lines.append("%s:%d: %s" % (fp, ln, m.group(0)[:500]))
        else:
            lines = text.splitlines()
            idx = [i for i, l in enumerate(lines) if rx.search(l)]
            if not idx:
                continue
            matched_files += 1
            if mode == "files":
                out_lines.append(fp)
            elif mode == "count":
                out_lines.append("%s:%d" % (fp, len(idx)))
            else:
                shown = set()
                for i in idx:
                    for j in range(max(0, i - ctxn), min(len(lines), i + ctxn + 1)):
                        if j in shown:
                            continue
                        shown.add(j)
                        sep = ":" if j == i else "-"
                        out_lines.append("%s%s%d%s %s" % (fp, sep, j + 1, sep, lines[j][:500]))
                    if len(out_lines) >= limit:
                        break
        if len(out_lines) >= limit:
            out_lines.append("…(结果超过 %d 行已截断)" % limit)
            break
    if not out_lines:
        return {"success": True, "result": "无匹配（%s）" % pattern}
    return {"success": True, "result": "%d 个文件匹配:\n%s" % (matched_files, "\n".join(out_lines))}


# ---------------- 框架接口 ----------------

TOOLS = [
    {"type": "function", "function": {
        "name": "write_file",
        "description": "写入整个文本文件（新建或覆盖）。用于 VEX 库(.vfl/.h)、Python 脚本、shelf 工具、.usda、JSON/配置等。"
                       "覆盖已有文件前必须先 read_file 读过它；改局部请用 edit_file（更省、更安全）。"
                       "不能写 .hip/.hda 等二进制场景文件、系统或 Houdini 安装目录。保留原文件的编码和换行风格。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "绝对路径（可含 $HIP/$HOME 等环境变量）"},
            "content": {"type": "string", "description": "完整文件内容"},
        }, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "edit_file",
        "description": "精确字符串替换修改文本文件：把 old_string 换成 new_string。必须先 read_file 读过该文件；"
                       "old_string 要与原文逐字一致（含缩进，不带 read_file 的行号前缀）且在文件中唯一，"
                       "否则带更多上下文或用 replace_all=true。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "绝对路径"},
            "old_string": {"type": "string", "description": "要替换的原文"},
            "new_string": {"type": "string", "description": "替换后的文本"},
            "replace_all": {"type": "boolean", "description": "替换全部出现处，默认 false"},
        }, "required": ["path", "old_string", "new_string"]}}},
    {"type": "function", "function": {
        "name": "glob_files",
        "description": "按通配模式查找文件（支持 **、*、?、{a,b}），结果按修改时间倒序。"
                       "找渲染输出、缓存序列、工程里的 .vfl/.py/.hda 时用它，比 execute_shell dir/ls 快且整洁。",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string", "description": "如 **/*.bgeo.sc、render/*.exr、**/*.{vfl,h}"},
            "path": {"type": "string", "description": "搜索根目录（绝对路径，如 $HIP）"},
            "limit": {"type": "integer", "description": "最多返回条数，默认 200"},
        }, "required": ["pattern", "path"]}}},
    {"type": "function", "function": {
        "name": "grep_files",
        "description": "用正则搜索文件内容。output_mode: files(只列文件, 默认) / content(匹配行, 可带上下文) / count(每文件计数)。"
                       "可用 glob 过滤文件类型。自动跳过二进制和 >20MB 文件。",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string", "description": "Python 正则"},
            "path": {"type": "string", "description": "文件或目录（绝对路径）"},
            "glob": {"type": "string", "description": "文件过滤，如 **/*.py 或 *.vfl"},
            "output_mode": {"type": "string", "enum": ["files", "content", "count"]},
            "context": {"type": "integer", "description": "content 模式下匹配行前后各带几行，默认 0"},
            "ignore_case": {"type": "boolean"},
            "multiline": {"type": "boolean", "description": "跨行匹配（. 匹配换行）"},
            "limit": {"type": "integer", "description": "最多输出行数，默认 200"},
        }, "required": ["pattern", "path"]}}},
]
READONLY = {"glob_files", "grep_files"}
CONFIRM = {"write_file", "edit_file"}
DEFERRED: set = set()

_HANDLERS = {"write_file": write_file, "edit_file": edit_file,
             "glob_files": glob_files, "grep_files": grep_files}


def handle(ctx, name, kw):
    fn = _HANDLERS.get(name)
    return fn(kw) if fn else None
