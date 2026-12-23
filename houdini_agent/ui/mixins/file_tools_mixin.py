# -*- coding: utf-8 -*-
"""ControllerFileToolsMixin — 读图/读文件/列目录工具（app 侧本地执行，不走 bridge）。

对齐 Claude Code 的 Read/Glob 语义：
- read_image: 本地图片 → base64 → _viewport_image 视觉通道（复用现成注入机制）
- read_file:  文本文件读取（带行号、分页、大小上限）
- list_directory: 目录列表（类型标注 + 可选深度）
"""

import os

from houdini_agent.utils.image_type import MODEL_IMAGE_TYPES, sniff

# 支持的图片格式（Qt/浏览器常见格式；exr/hdr 通过转换通道，见 read_image）
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

# 大文本读取上限
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_LINE_CHARS = 2000
DEFAULT_LINES_PER_PAGE = 1000


class ControllerFileToolsMixin:
    # ---------------- read_image ----------------

    def _tool_read_image(self, kwargs):
        """读取本地图片，base64 后走 _viewport_image 视觉通道注入给模型。"""
        path = str((kwargs or {}).get("path") or "").strip()
        if not path:
            return {"success": False, "error": "缺少 path 参数"}
        if not os.path.isfile(path):
            return {"success": False, "error": "文件不存在: %s" % path}
        ext = os.path.splitext(path)[1].lower()
        if ext in (".exr", ".hdr"):
            # 高动态范围格式：模型视觉模型通常不吃 exr；先降调到 sdr png
            converted = self._convert_hdr_to_sdr(path)
            if not converted:
                return {"success": False, "error":
                        "%s 是高动态范围格式，本机转换失败（需要 PIL/OIIO）。"
                        "可用 hython 侧工具转 png 后再读。" % ext}
            path, ext = converted, ".png"
        if ext not in IMAGE_EXTS:
            return {"success": False, "error":
                    "不支持的图片格式 %s（支持: png/jpg/webp/gif/bmp；"
                    "exr/hdr 会自动转 png）" % ext}
        size = os.path.getsize(path)
        if size > 20 * 1024 * 1024:
            return {"success": False, "error": "图片超过 20MB，先缩小再读"}

        try:
            import base64
            with open(path, "rb") as f:
                raw = f.read()
        except Exception as e:
            return {"success": False, "error": "读取失败: %s" % e}

        media = sniff(raw)      # 看内容不看扩展名：网上下载的 .jpg 常常是 WebP，标错格式接口会拒收
        if not media:
            return {"success": False, "error":
                    "%s 的内容不是图片（扩展名是 %s）。如果是下载来的，可能存成了网页或错误页，检查下载地址。"
                    % (os.path.basename(path), ext)}
        if media not in MODEL_IMAGE_TYPES:      # BMP：模型不收，转成 PNG
            from PySide6.QtCore import QBuffer, QIODevice
            from PySide6.QtGui import QImage
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            if not QImage.fromData(raw).save(buf, "PNG"):
                return {"success": False, "error": "图片已损坏，无法解码: %s" % path}
            raw, media = bytes(buf.data()), "image/png"
        b64 = base64.b64encode(raw).decode("ascii")
        w, h = self._probe_image_size(path)
        res = {
            "success": True,
            "result": "已加载图片 %s (%d×%d px, %.1f KB, %s)。图片已附在本消息中，请直接查看。"
                      % (os.path.basename(path), w, h, size / 1024.0, media),
            "error": "",
        }
        res["_viewport_image"] = b64
        res["_image_media_type"] = media
        res["_image_note"] = ("[图片已加载: %s] 请查看图片内容并据此继续任务。"
                              % os.path.basename(path))
        return res

    def _convert_hdr_to_sdr(self, path):
        """EXR/HDR → PNG 降调（尽力而为：有 PIL 用 PIL，无则失败）。
        输出写到 App 缓存目录（不污染用户的渲染输出目录）；同一源文件
        （按 mtime+大小）复用缓存，避免每次读都重转。"""
        try:
            from PIL import Image
            import numpy as np
            img = Image.open(path)
            arr = np.asarray(img).astype("float64")
            if arr.ndim == 3 and arr.shape[2] >= 4:
                arr = arr[..., :3]   # 去掉 alpha（预乘会染黑 RGB）
            arr = np.nan_to_num(arr, nan=0.0, posinf=64.0, neginf=0.0)
            arr = np.clip(arr, 0.0, None)
            # 简单 reinhard-ish tone map 到 0-255
            arr = arr / (1.0 + arr)
            arr = (arr ** (1.0 / 2.2) * 255).clip(0, 255).astype("uint8")
            d = self._image_dir()
            if d is not None:
                out_dir = str(d)
            else:
                out_dir = os.environ.get(
                    "TEMP", os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp"))
            os.makedirs(out_dir, exist_ok=True)
            st = os.stat(path)
            key = "%s_%d_%d" % (os.path.splitext(os.path.basename(path))[0],
                                int(st.st_mtime), st.st_size)
            out = os.path.join(out_dir, key + "_sdr.png")
            if not os.path.exists(out):
                Image.fromarray(arr).save(out)
            return out
        except Exception:
            return None

    @staticmethod
    def _probe_image_size(path):
        try:
            from PIL import Image
            with Image.open(path) as im:
                return im.size
        except Exception:
            return (0, 0)

    # ---------------- read_file ----------------

    def _tool_read_file(self, kwargs):
        """读文本文件：带行号输出、分页（offset/limit）、大小上限。
        Claude Code Read 风格——模型按行号引用内容。"""
        path = str((kwargs or {}).get("path") or "").strip()
        if not path:
            return {"success": False, "error": "缺少 path 参数"}
        if not os.path.isfile(path):
            return {"success": False, "error": "文件不存在: %s" % path}
        size = os.path.getsize(path)
        if size > MAX_TEXT_BYTES:
            return {"success": False, "error":
                    "文件 %.1fMB 超过上限 %.1fMB——用 offset/limit 分页或先用"
                    " execute_shell 截取。" % (size / 1048576.0,
                                              MAX_TEXT_BYTES / 1048576.0)}
        offset = max(1, int(kwargs.get("offset", 1) or 1))
        limit = max(1, min(int(kwargs.get("limit", DEFAULT_LINES_PER_PAGE) or
                           DEFAULT_LINES_PER_PAGE), 2000))
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except Exception as e:
            return {"success": False, "error": "读取失败: %s" % e}

        total = len(lines)
        if offset > total and total:
            return {"success": False, "error":
                    "offset %d 超出总行数 %d" % (offset, total)}
        sel = lines[offset - 1:offset - 1 + limit]
        out = []
        for i, line in enumerate(sel, start=offset):
            line = line.rstrip("\r\n")
            if len(line) > MAX_LINE_CHARS:
                line = line[:MAX_LINE_CHARS] + " …(truncated)"
            out.append("%6d| %s" % (i, line))
        body = "\n".join(out)
        more = (offset - 1 + len(sel)) < total
        try:   # read-before-write 守卫：edit_file/write_file 以此为准
            from houdini_agent.core.app_tools.file_ops import mark_read
            mark_read(path)
        except Exception:
            pass
        tail = ("\n[%d/%d 行，继续读用 offset=%d]"
                % (offset - 1 + len(sel), total, offset + limit)) if more \
            else ("\n[%d 行全部显示]" % total if total else "[空文件]")
        return {"success": True, "result": body + tail, "error": ""}

    # ---------------- list_directory ----------------

    def _tool_list_directory(self, kwargs):
        """列目录：类型标注、human-readable 大小、按类型排序。"""
        path = str((kwargs or {}).get("path") or "").strip() or os.getcwd()
        if not os.path.isdir(path):
            return {"success": False, "error": "目录不存在: %s" % path}
        try:
            entries = list(os.scandir(path))
        except Exception as e:
            return {"success": False, "error": "读取失败: %s" % e}
        dirs, files = [], []
        for e in entries:
            try:
                if e.is_dir():
                    dirs.append(e.name + "/")
                else:
                    sz = e.stat().st_size
                    files.append((e.name, sz))
            except Exception:
                continue
        dirs.sort(key=str.lower)
        files.sort(key=lambda x: x[0].lower())
        out = ["%s  (%d 个子目录, %d 个文件)" % (path, len(dirs), len(files))]
        for d in dirs:
            out.append("  " + d)
        for name, sz in files:
            if sz >= 1048576:
                size = "%.1fMB" % (sz / 1048576.0)
            elif sz >= 1024:
                size = "%.1fKB" % (sz / 1024.0)
            else:
                size = "%dB" % sz
            out.append("  %s (%s)" % (name, size))
        result = "\n".join(out)
        if len(result) > 18000:
            result = result[:18000] + "\n…(truncated — 用更具体的子目录)"
        return {"success": True, "result": result, "error": ""}

    # ---------------- 分派接入 ----------------

    def _dispatch_skill_tool(self, tool_name, kwargs):
        """list_skills / run_skill 全在 app 侧执行：skill 是 Markdown 文件，跟 Houdini 连没连上无关。"""
        try:
            from houdini_agent.skills import _load_all, _registry, _run_skillmd, list_skills_text
            _load_all()
        except Exception as e:
            return {"success": False, "error": "skills 模块加载失败: %s" % e}
        if tool_name == "list_skills":
            return {"success": True, "result": list_skills_text()}
        skill_name = str((kwargs or {}).get("skill_name") or "").strip()
        if not skill_name:
            return {"success": False, "error": "缺少 skill_name 参数"}
        entry = _registry.get(skill_name)
        if entry is None:
            return {"success": False, "error": "Skill 不存在: %s。用 list_skills 查看可用的 skill。" % skill_name}
        return _run_skillmd(skill_name, entry, kwargs.get("resource"), kwargs.get("offset"))

    def _dispatch_file_tool(self, tool_name, kwargs):
        if tool_name == "read_image":
            return self._tool_read_image(kwargs)
        if tool_name == "read_file":
            return self._tool_read_file(kwargs)
        if tool_name == "list_directory":
            return self._tool_list_directory(kwargs)
        return None
