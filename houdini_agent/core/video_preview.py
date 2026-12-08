# -*- coding: utf-8 -*-
"""对话里的视频预览：找出工具刚生成的视频 / 图片序列，转成界面能播的 WebM。

界面是 QtWebEngine（Chromium，不含专利解码器）：H.264 / H.265 / ProRes 都放不了，只认 VP8 / VP9 / AV1。
所以除了本来就是 VP9 / AV1 的文件，一律用 FFmpeg 转成 VP9（没有 libvpx 时用 AV1）的 WebM 放进缓存。
FFmpeg 依次找：PATH 里的 ffmpeg、Houdini 自带的 hffmpeg。图片序列（渲染帧、flipbook）也一样转成视频。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterable, List, Optional

VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".mpg", ".mpeg", ".wmv", ".gif"}
FRAME_EXT = {".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".tga", ".bmp", ".webp", ".dpx", ".hdr"}
MIN_SEQ_FRAMES = 8           # 自动识别时，少于这么多帧不当序列（单张图走图片预览）
DEFAULT_FPS = 24.0
MAX_EDGE = 1280              # 预览分辨率上限（长边），原片更小就不放大
_PLAYABLE_CODECS = {"vp8", "vp9", "av1"}
_PLAYABLE_EXT = {".webm", ".mp4", ".mkv"}

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

NO_FFMPEG = ("这个视频要先转码才能在对话里播放，但没找到 FFmpeg。装 FFmpeg（加进 PATH）或装 Houdini "
             "（自带 hffmpeg）后点「重试」；也可以用系统播放器打开。")


# ---------------- FFmpeg ----------------

_ff_lock = threading.Lock()
_ff_cache: dict = {}


def _houdini_bins() -> List[Path]:
    out = []
    hfs = os.environ.get("HFS")
    if hfs:
        out.append(Path(hfs) / "bin")
    try:
        from houdini_agent.launcher.houdini_discovery import find_houdini_installs
        for it in find_houdini_installs():
            out.append(Path(it["exe"]).parent)
    except Exception:
        pass
    return out


def find_ffmpeg() -> Optional[dict]:
    """{"ffmpeg": 路径, "encoders": set}；找不到返回 None。结果缓存（找不到的不缓存，装好后重试能找到）。"""
    with _ff_lock:
        if _ff_cache.get("ok"):
            return _ff_cache["ok"]
        cands = []
        exe = ".exe" if sys.platform == "win32" else ""
        for name in ("ffmpeg",):
            p = shutil.which(name)
            if p:
                cands.append(p)
        for b in _houdini_bins():
            p = b / ("hffmpeg" + exe)
            if p.is_file():
                cands.append(str(p))
        for p in cands:
            enc = _encoders(p)
            if enc is not None and ({"libvpx-vp9", "libsvtav1", "libaom-av1", "libvpx"} & enc):
                _ff_cache["ok"] = {"ffmpeg": p, "encoders": enc}
                return _ff_cache["ok"]
        return None


def _encoders(ffmpeg: str) -> Optional[set]:
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, timeout=20,
                           creationflags=_NOWIN)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    names = set()
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        m = re.match(r"\s*[VAS][\w.]{5}\s+(\S+)", line)
        if m:
            names.add(m.group(1))
    return names


# ---------------- 图片序列 ----------------

_NUM_RE = re.compile(r"^(.*?)(\d+)(\.[A-Za-z0-9]+)$")
_TOKEN_RE = re.compile(r"\$F(\d?)|\$\{F(\d?)\}|<F(\d?)>|(#+)|%0?(\d*)d|\{frame_number\}", re.I)


def _seq_of(path: Path) -> Optional[dict]:
    """path 是一帧（name.0012.png）或带帧号占位符（name.$F4.png / ####）的路径 → 序列信息；不是返回 None。"""
    name = path.name
    folder = path.parent
    if _TOKEN_RE.search(name):
        head, tail = _TOKEN_RE.split(name, 1)[0], _TOKEN_RE.split(name)[-1]
        pat = re.compile(re.escape(head) + r"(\d+)" + re.escape(tail) + "$")
    else:
        m = _NUM_RE.match(name)
        if not m:
            return None
        head, tail = m.group(1), m.group(3)
        pat = re.compile(re.escape(head) + r"(\d+)" + re.escape(tail) + "$")
    if Path(tail).suffix.lower() not in FRAME_EXT and tail.lower() not in FRAME_EXT:
        return None
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    frames = []
    for e in entries:
        m = pat.match(e)
        if m:
            frames.append((int(m.group(1)), len(m.group(1)), e))
    if not frames:
        return None
    frames.sort()
    pads = {f[1] for f in frames}
    padded = len(pads) == 1 and all(len(str(f[0])) <= f[1] for f in frames)
    first = frames[0][0]
    # 从第一帧起连续的那一段（FFmpeg 的 image2 遇到缺帧就停）
    count = 1
    for a, b in zip(frames, frames[1:]):
        if b[0] != a[0] + 1:
            break
        count += 1
    newest = max((folder / f[2]).stat().st_mtime for f in frames[-min(len(frames), 5):])
    return {
        "folder": str(folder), "head": head, "tail": tail, "first": first, "count": count,
        "total": len(frames), "pattern": head + ("%0" + str(frames[0][1]) + "d" if padded else "%d") + tail,
        "display": head + "#" * (frames[0][1] if padded else 1) + tail,
        "first_file": str(folder / frames[0][2]), "last_file": str(folder / frames[count - 1][2]),
        "mtime": newest,
    }


# ---------------- 从工具结果里找新生成的视频 ----------------

_EXTS = "|".join(sorted({e[1:] for e in VIDEO_EXT | FRAME_EXT}, key=len, reverse=True))
_WIN_PATH = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]:[\\/][^\"'<>|?*\r\n\t]*?\.(?:%s))(?![\w])" % _EXTS, re.I)
_POSIX_PATH = re.compile(r"(?<![\w:])(/(?:[^\s\"'<>|?*:]+/)+[^\s\"'<>|?*/:]+?\.(?:%s))(?![\w])" % _EXTS, re.I)
_WIN_DIR = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]:[\\/][^\"'<>|?*\r\n\t:]*)")
_DRIVE = re.compile(r"[A-Za-z]:[\\/]")


def _strings(obj, out: List[str], budget: List[int]) -> None:
    if budget[0] <= 0:
        return
    if isinstance(obj, str):
        s = obj[:budget[0]]
        budget[0] -= len(s)
        out.append(s)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.startswith("_"):      # _viewport_image 之类的内部字段（base64）
                continue
            _strings(v, out, budget)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _strings(v, out, budget)


def candidate_paths(args, result) -> List[str]:
    texts: List[str] = []
    _strings(args, texts, [50_000])
    _strings(result, texts, [200_000])
    found, seen = [], set()
    for t in texts:
        for rx in (_WIN_PATH, _POSIX_PATH):
            for m in rx.finditer(t):
                p = m.group(1).strip().rstrip(".,;)")
                # "D:/a.txt, then D:/b.mp4" 会整段匹配上：从最后一个盘符起截
                starts = [d.start() for d in _DRIVE.finditer(p)]
                if len(starts) > 1:
                    p = p[starts[-1]:]
                if p.lower() not in seen:
                    seen.add(p.lower())
                    found.append(p)
    return found


def candidate_dirs(args, result) -> List[str]:
    """参数 / 结果里出现的、确实存在的目录（渲染输出目录）。"""
    texts: List[str] = []
    _strings(args, texts, [20_000])
    _strings(result, texts, [50_000])
    out, seen = [], set()
    for t in texts:
        for m in _WIN_DIR.finditer(t):
            raw = m.group(1).strip()
            # 路径后面常跟着别的话（"D:/out/frames 里有 120 帧"）：整段不是目录时按空格往前截
            cuts = [len(raw)] + [i for i in range(len(raw) - 1, 3, -1) if raw[i] == " "][:6]
            for c in cuts:
                p = raw[:c].rstrip(" .,;)/\\")
                low = p.lower()
                if len(p) < 4 or low in seen:
                    continue
                try:
                    if os.path.isdir(p):
                        seen.add(low)
                        out.append(p)
                        break
                except (OSError, ValueError):
                    break
    return out[:8]


def _item_for_file(p: Path, since: float, min_frames: int) -> Optional[dict]:
    ext = p.suffix.lower()
    if ext in VIDEO_EXT:
        try:
            st = p.stat()
        except OSError:
            return None
        if st.st_mtime < since or st.st_size < 1024:
            return None
        return {"kind": "video", "path": str(p), "key": "v|%s" % str(p).lower()}
    if ext in FRAME_EXT or _TOKEN_RE.search(p.name):
        seq = _seq_of(p)
        if not seq or seq["count"] < min_frames or seq["mtime"] < since:
            return None
        return {"kind": "sequence", "path": os.path.join(seq["folder"], seq["display"]), "seq": seq,
                "key": "s|%s" % os.path.join(seq["folder"], seq["head"] + "|" + seq["tail"]).lower()}
    return None


def find_outputs(args, result, since: float, exclude_dirs: Iterable[str] = ()) -> List[dict]:
    """工具参数和结果里提到的、本轮（since 之后）新写出的视频和图片序列。"""
    excl = [os.path.normcase(os.path.abspath(d)) for d in exclude_dirs if d]
    items, keys = [], set()

    def add(it):
        if it and it["key"] not in keys:
            folder = os.path.normcase(os.path.abspath(os.path.dirname(it["path"])))
            if any(folder.startswith(e) for e in excl):
                return
            keys.add(it["key"])
            items.append(it)

    for raw in candidate_paths(args, result):
        try:
            add(_item_for_file(Path(raw), since, MIN_SEQ_FRAMES))
        except (OSError, ValueError):
            continue
    # 只给了输出目录（UE Movie Render Queue、ROP 输出目录）：看目录里本轮新写的文件
    if not items:
        for d in candidate_dirs(args, result):
            try:
                names = sorted(os.listdir(d))[:5000]
            except OSError:
                continue
            for n in names:
                p = Path(d) / n
                if p.suffix.lower() in VIDEO_EXT | FRAME_EXT and p.is_file():
                    add(_item_for_file(p, since, MIN_SEQ_FRAMES))
    return items[:4]


def item_for_path(path: str, fps: float = 0) -> dict:
    """show_video 工具：用户 / 模型指定的路径 → 预览条目（不看时间）。出错抛 ValueError。"""
    p = Path(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
    if p.is_dir():
        for n in sorted(os.listdir(p)):
            q = p / n
            it = _item_for_file(q, 0, 2) if q.is_file() and q.suffix.lower() in VIDEO_EXT | FRAME_EXT else None
            if it:
                return dict(it, fps=fps)
        raise ValueError("文件夹里没有视频或图片序列：%s" % p)
    it = _item_for_file(p, 0, 2)
    if it:
        return dict(it, fps=fps)
    if not p.exists() and not _TOKEN_RE.search(p.name):
        raise ValueError("文件不存在：%s" % p)
    if p.suffix.lower() in FRAME_EXT:
        raise ValueError("%s 是单张图片，不是序列（看单张图用 read_image）" % p.name)
    raise ValueError("不是视频或图片序列：%s" % p.name)


# ---------------- 探测 + 转码 ----------------

def _probe(ffmpeg: str, args: List[str]) -> dict:
    """ffmpeg -i 的 stderr 里取时长 / 编码 / 尺寸 / 帧率 / 有无音频。"""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner"] + args, capture_output=True, timeout=30, creationflags=_NOWIN)
        err = r.stderr.decode("utf-8", "replace")
    except Exception as e:
        return {"error": str(e)}
    info = {"audio": bool(re.search(r"Stream #\S+.*?: Audio:", err))}
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Stream #\S+.*?: Video: (\w+)[^\n]*?, (\d{2,5})x(\d{2,5})", err)
    if m:
        info.update(codec=m.group(1).lower(), width=int(m.group(2)), height=int(m.group(3)))
    m = re.search(r"Video: [^\n]*?, (\d+(?:\.\d+)?) fps", err) or re.search(r"Video: [^\n]*?, (\d+(?:\.\d+)?) tbr", err)
    if m:
        info["fps"] = float(m.group(1))
    if "codec" not in info:
        tail = [l for l in err.strip().splitlines() if l.strip()][-1:] or ["无法读取"]
        info["error"] = tail[0][:300]
    return info


def _cache_key(item: dict) -> str:
    if item["kind"] == "video":
        st = os.stat(item["path"])
        raw = "%s|%d|%d" % (item["path"].lower(), st.st_size, int(st.st_mtime))
    else:
        s = item["seq"]
        raw = "%s|%d|%d|%s|%s" % (item["key"], s["first"], s["count"], int(s["mtime"]), item.get("fps") or "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def prepare(item: dict, cache_dir: Path, stop=None) -> dict:
    """转出可播放的预览。返回 {"ok", "play", "width", "height", "fps", "duration", "frames", "audio", "error"}。"""
    is_seq = item["kind"] == "sequence"
    if is_seq:
        seq = _seq_of(Path(item["seq"]["first_file"])) or item["seq"]      # 渲染可能还在写，重新数一遍帧
        item = dict(item, seq=seq)
    else:
        if not os.path.isfile(item["path"]):
            return {"ok": False, "error": "文件不存在：%s" % item["path"]}
        _wait_stable(item["path"])
    ext = Path(item["path"]).suffix.lower()
    ff = find_ffmpeg()
    if ff is None:
        if not is_seq and ext == ".webm":       # 多半就是 VP8 / VP9，直接放
            return {"ok": True, "play": item["path"], "direct": True}
        return {"ok": False, "error": NO_FFMPEG, "need_ffmpeg": True}
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = _cache_key(item)
    meta_p = cache_dir / (key + ".json")
    if meta_p.is_file():
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            if meta.get("direct") or os.path.isfile(meta.get("play", "")):
                return meta
        except Exception:
            pass

    fps = float(item.get("fps") or 0)
    if is_seq:
        seq = item["seq"]
        fps = fps or DEFAULT_FPS
        src_args = ["-framerate", "%g" % fps, "-start_number", str(seq["first"])]
        if Path(seq["tail"]).suffix.lower() == ".exr":
            src_args += ["-apply_trc", "iec61966_2_1"]       # 线性 EXR → sRGB 显示
        src_args += ["-i", os.path.join(seq["folder"], seq["pattern"])]
        info = _probe(ff["ffmpeg"], src_args)
        info["fps"], info["frames"] = fps, seq["count"]
        info["duration"] = seq["count"] / fps
        info["audio"] = False
    else:
        src_args = ["-i", item["path"]]
        info = _probe(ff["ffmpeg"], src_args)
    if info.get("error") and "codec" not in info:
        return {"ok": False, "error": "读不了这个%s：%s" % ("序列" if is_seq else "视频", info["error"])}
    base = {k: info.get(k) for k in ("width", "height", "fps", "duration", "audio", "frames") if info.get(k) is not None}

    if not is_seq and info.get("codec") in _PLAYABLE_CODECS and ext in _PLAYABLE_EXT:
        meta = dict(base, ok=True, play=item["path"], direct=True)
        _write_meta(meta_p, meta)
        return meta

    out = cache_dir / (key + ".webm")
    tmp = cache_dir / (key + ".part.webm")
    w = info.get("width") or MAX_EDGE
    scale = "scale='trunc(min(%d,iw)/2)*2':-2:flags=bicubic" % MAX_EDGE if w >= (info.get("height") or 0) \
        else "scale=-2:'trunc(min(%d,ih)/2)*2':flags=bicubic" % MAX_EDGE
    vf = scale + ",format=yuv420p"
    enc = ff["encoders"]
    if "libvpx-vp9" in enc:
        venc = ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1",
                "-crf", "32", "-b:v", "0"]
    elif "libsvtav1" in enc:
        venc = ["-c:v", "libsvtav1", "-preset", "12", "-crf", "38"]
    elif "libaom-av1" in enc:
        venc = ["-c:v", "libaom-av1", "-cpu-used", "8", "-usage", "realtime", "-crf", "38", "-b:v", "0"]
    else:
        venc = ["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-crf", "10", "-b:v", "4M"]
    if info.get("audio") and "libopus" in enc:
        aenc = ["-map", "0:a:0?", "-c:a", "libopus", "-b:a", "96k"]
    elif info.get("audio") and "vorbis" in enc:
        aenc = ["-map", "0:a:0?", "-c:a", "vorbis", "-strict", "-2", "-ac", "2", "-b:a", "128k"]
    else:
        aenc = ["-an"]
    cmd = [ff["ffmpeg"], "-y", "-hide_banner", "-loglevel", "error", "-nostdin"] + src_args + \
          ["-map", "0:v:0", "-vf", vf] + venc + aenc + ["-f", "webm", str(tmp)]
    dur = float(info.get("duration") or 60)
    limit = max(120.0, dur * 6)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=_NOWIN)
    except Exception as e:
        return {"ok": False, "error": "启动 FFmpeg 失败：%s" % e}
    t0 = time.time()
    while proc.poll() is None:
        if (stop and stop()) or time.time() - t0 > limit:
            proc.kill()
            proc.wait()
            _rm(tmp)
            return {"ok": False, "error": "已停止" if stop and stop() else "转码超时（%d 秒）" % limit}
        time.sleep(0.2)
    err = proc.stderr.read().decode("utf-8", "replace").strip() if proc.stderr else ""
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        _rm(tmp)
        return {"ok": False, "error": "转码失败：%s" % (err.splitlines()[-1][:300] if err else "FFmpeg 退出码 %s" % proc.returncode)}
    os.replace(str(tmp), str(out))
    meta = dict(base, ok=True, play=str(out))
    _write_meta(meta_p, meta)
    prune_cache(cache_dir)
    return meta


def _wait_stable(path: str, wait: float = 3.0) -> None:
    """文件还在被写（渲染 / 导出没结束）时等它大小不再变化，最多 wait 秒。"""
    end = time.time() + wait
    last = -1
    while time.time() < end:
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if size == last:
            return
        last = size
        time.sleep(0.4)


def _write_meta(p: Path, meta: dict) -> None:
    try:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp), str(p))
    except OSError:
        pass


def _rm(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass


def prune_cache(cache_dir: Path, max_bytes: int = 2 * 1024 ** 3) -> None:
    """缓存超过 max_bytes 时从最久没用的删起。"""
    try:
        files = [(f.stat().st_atime, f.stat().st_size, f) for f in cache_dir.glob("*.webm")]
    except OSError:
        return
    total = sum(s for _, s, _ in files)
    for _, size, f in sorted(files, key=lambda x: x[0]):
        if total <= max_bytes:
            break
        _rm(f)
        _rm(f.with_suffix(".json"))
        total -= size


def describe(item: dict, meta: dict) -> str:
    """给模型看的一行：显示了什么、多大。"""
    name = os.path.basename(item["path"])
    bits = []
    if meta.get("width"):
        bits.append("%dx%d" % (meta["width"], meta["height"]))
    if meta.get("fps"):
        bits.append("%g fps" % meta["fps"])
    if item["kind"] == "sequence":
        bits.append("%d 帧" % item["seq"]["count"])
    if meta.get("duration"):
        bits.append("%.1f 秒" % meta["duration"])
    return "%s（%s）" % (name, "，".join(bits)) if bits else name
