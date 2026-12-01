# -*- coding: utf-8 -*-
"""ControllerMarkdownMixin — 回答文本切分（prose / code 段）与 <think> 标签拆分。
渲染（Markdown、公式、代码高亮）全部在 Web 前端完成，这里只产出原文。"""


class ControllerMarkdownMixin:
    @staticmethod
    def _is_lang_tag(s):
        """A fence's first line counts as a language tag only if it is a short
        ASCII token (vex / py3 / c++ ...). CJK text there is narration."""
        import re as _re
        return bool(s) and bool(_re.fullmatch(r"[A-Za-z0-9+#._-]{1,16}", s))

    @classmethod
    def _parse_answer(cls, text):
        """Split markdown into prose/code segments.

        Deterministic contract (mirrored in the system prompt): a fenced block
        is a CODE CARD only when its first line is a language tag
        (```vex / ```python ...). Bare ``` fences are narration and render as
        prose — no content sniffing, so Chinese reasoning narration can never
        show up as an ugly unbounded code card again."""
        import re as _re
        segs = []
        parts = _re.split(r"```", text)
        for i, part in enumerate(parts):
            if i % 2 == 0:
                if part.strip():
                    segs.append({"kind": "prose", "md": part.strip("\n")})
            else:
                lines = part.split("\n")
                first = lines[0].strip()
                if cls._is_lang_tag(first):
                    code = "\n".join(lines[1:]).strip("\n")
                    segs.append({"kind": "code", "lang": first, "code": code})
                else:
                    segs.append({"kind": "prose", "md": part.strip("\n")})
        return segs or [{"kind": "prose", "md": text}]

    def _split(self, chunk):
        self._cbuf += chunk
        OPEN, CLOSE = "<think>", "</think>"
        vis, thk = [], []
        while True:
            if not self._in_think:
                i = self._cbuf.find(OPEN)
                if i < 0:
                    keep = self._tail_keep(self._cbuf, OPEN)
                    cut = len(self._cbuf) - keep
                    vis.append(self._cbuf[:cut]); self._cbuf = self._cbuf[cut:]
                    break
                vis.append(self._cbuf[:i]); self._cbuf = self._cbuf[i + len(OPEN):]; self._in_think = True
            else:
                j = self._cbuf.find(CLOSE)
                if j < 0:
                    keep = self._tail_keep(self._cbuf, CLOSE)
                    cut = len(self._cbuf) - keep
                    thk.append(self._cbuf[:cut]); self._cbuf = self._cbuf[cut:]
                    break
                thk.append(self._cbuf[:j]); self._cbuf = self._cbuf[j + len(CLOSE):]; self._in_think = False
        return "".join(vis), "".join(thk)

    @staticmethod
    def _tail_keep(s, tag):
        m = min(len(tag) - 1, len(s))
        for k in range(m, 0, -1):
            if s.endswith(tag[:k]):
                return k
        return 0
