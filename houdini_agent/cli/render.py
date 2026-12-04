# -*- coding: utf-8 -*-
"""把桌面版的对话行（WebBridge 的 rows / row 事件，与网页前端同一份数据）画到终端。

终端只能往下写，所以：
- 正文边生成边输出（只追加新写出的部分）；代码块写完整后再整块输出；
- 工具行开始执行时打一行「● 工具名(参数)」，结束时打「⎿ 结果」；思考结束后打一行摘要；
- 确认卡 / 提问卡 / 计划卡出现时交给 on_interact，由 App 在输入行上问用户。
"""

import json
import os
import time
from urllib.parse import unquote, urlparse

from .term import c, clip, indent, width

TOOL_DETAIL_LINES = 6


def file_path_of(src):
    """file:/// URL → 本地路径；其它（http / data:）原样返回。"""
    s = str(src or "")
    if s.startswith("file:"):
        p = unquote(urlparse(s).path)
        if os.name == "nt" and len(p) > 2 and p[0] == "/" and p[2] == ":":
            p = p[1:]
        return p.replace("/", os.sep)
    if s.startswith("data:"):
        return "(内嵌图片)"
    return s


class RowState:
    def __init__(self):
        self.done = 0            # 已整块输出完的块数
        self.prose = ""          # 当前正在流式输出的正文块已输出的文字
        self.tools = {}          # exec 块下标 -> {行号: "started"|"done"}
        self.shells = {}         # exec 块下标 -> 已输出的 python / shell 数
        self.seen = {}           # 块下标 -> 上次输出时的签名（todo / meshy / 计划等会原地更新的块）
        self.footer = False


class Renderer:
    def __init__(self, out, on_interact, verbose=False):
        self.out = out                   # out(text)：写一行（App 负责清掉提示符）
        self.on_interact = on_interact   # on_interact(kind, data)
        self.verbose = verbose
        self.rows = {}                   # 行号 -> RowState
        self.plan_seen = {}              # 行号 -> 计划签名
        self.skip_user = set()           # 本终端自己发出的文字，不再回显
        self.running = False
        self.asked = set()               # 已经发起过交互的 cid / qid / 计划
        self.activity = ""               # 输入框上方的状态：正在做什么

    # ---------------- 事件入口 ----------------
    def reset(self, rows, replay):
        """整段对话换了（切换 / 恢复会话）：replay=True 时把历史整理后输出一遍。"""
        self.rows = {}
        self.plan_seen = {}
        if not replay:
            for r in rows:
                self._mark_all_seen(r)
            return
        for r in rows:
            self.row(r, history=True)

    def _mark_all_seen(self, row):
        st = RowState()
        blocks = row.get("blocks") or []
        st.done = len(blocks)
        st.footer = True
        self.rows[row["index"]] = st
        if row.get("type") == "plan":
            self.plan_seen[row["index"]] = self._plan_sig(row.get("payload") or {})

    def row(self, row, history=False):
        kind = row.get("type")
        idx = row.get("index", 0)
        if kind == "user":
            if idx in self.rows:
                return
            self.rows[idx] = RowState()
            self._user(row.get("payload") or {}, history)
        elif kind == "plan":
            self._plan(idx, row.get("payload") or {}, history)
        elif kind == "ai":
            self._ai(idx, row, history)

    # ---------------- 用户行 ----------------
    def _user(self, p, history):
        text = str(p.get("text") or "")
        if not history and text in self.skip_user:
            self.skip_user.discard(text)
            return
        lines = text.splitlines() or [""]
        self.out("")
        self.out(c("› ", "accent", "bold") + c(lines[0], "bold"))
        for ln in lines[1:]:
            self.out("  " + c(ln, "bold"))
        for im in p.get("images") or []:
            self.out(c("  [图片] " + file_path_of(im), "gray"))

    # ---------------- AI 行 ----------------
    def _ai(self, idx, row, history):
        st = self.rows.get(idx)
        if st is None:
            st = self.rows[idx] = RowState()
        blocks = row.get("blocks") or []
        p = row.get("payload") or {}
        finished = history or "done_ts" in p or not self.running
        i = st.done
        while i < len(blocks):
            b = blocks[i]
            last = i == len(blocks) - 1
            settled = self._block(st, i, b, settled=(not last) or finished, history=history)
            if not settled:
                break
            st.done = i + 1
            st.prose = ""
            i += 1
        # 已经输出完的块里，会原地更新的（todo / meshy 进度）再看一眼
        for j in range(min(st.done, len(blocks))):
            k = blocks[j].get("kind")
            if k in ("todo", "meshy") and not history:
                self._live_update(st, j, blocks[j])
        if finished and st.done >= len(blocks) and not st.footer and "done_ts" in p:
            st.footer = True
            if not history:
                self._footer(p)

    def _footer(self, p):
        bits = []
        if p.get("duration_s"):
            bits.append("%ss" % p["duration_s"])
        if p.get("tool_calls"):
            bits.append("%d 个工具" % p["tool_calls"])
        if p.get("turn_tokens"):
            bits.append("%s tokens" % _fmt_k(p["turn_tokens"]))
        if bits:
            self.out(c("  " + " · ".join(bits), "gray"))

    def _block(self, st, i, b, settled, history):
        """输出第 i 块。返回 True = 这块已经完全输出（之后不再看它）。"""
        k = b.get("kind")
        if k == "prose":
            return self._prose(st, b, settled)
        if k == "code":
            if not settled:
                return False
            lang = b.get("lang") or ""
            self.out(c("  ```" + lang, "gray"))
            for ln in str(b.get("code") or "").splitlines():
                self.out("  " + c(ln, "cyan"))
            self.out(c("  ```", "gray"))
            return True
        if k == "exec":
            return self._exec(st, i, b, settled, history)
        if k in ("thinking", "thinking_group"):
            if settled and self.verbose:
                self.out(c(indent(clip(b.get("text") or "", 400), "  ✻ "), "gray"))
            return settled
        if k == "todo":
            self._todo(st, i, b)
            return True
        if k in ("nodeop", "nodeop_group"):
            if not settled:
                return False
            self._nodeops(b.get("ops") or [b], history)
            return True
        if k == "image":
            self.out(c("  ▣ 图片：", "gray") + file_path_of(b.get("src")))
            return True
        if k == "concept":
            for im in b.get("images") or []:
                self.out(c("  ▣ ", "gray") + file_path_of(im.get("src") if isinstance(im, dict) else im))
            return settled
        if k == "meshy":
            if history or b.get("done"):
                self._meshy_done(b)
                return True
            self._live_update(st, i, b)
            return settled
        if k == "confirm":
            return self._confirm(b, history)
        if k == "askq":
            return self._askq(b, history)
        if k == "compaction":
            if b.get("state") == "running" and not history:
                return False
            self.out(c("  ⟳ 上下文已压缩 %s → %s tokens" % (_fmt_k(b.get("before_tokens")), _fmt_k(b.get("after_tokens"))), "gray")
                     if b.get("state") != "running" else c("  ⟳ 正在压缩上下文…", "gray"))
            return True
        if k == "steer":
            if history:
                self.out(c("  ↳ 你在运行中补充：", "gray") + str(b.get("text") or ""))
            return True
        if k in ("queued", "planstream"):
            return settled
        return settled

    def _prose(self, st, b, settled):
        text = str(b.get("md") or "")
        notice = b.get("notice")
        if notice:
            if not settled:
                return False
            if notice == "error":
                self.out(c("  ✗ " + text, "red"))
                if b.get("hint"):
                    self.out(c("    " + str(b["hint"]), "yellow"))
            else:
                self.out(c("  ■ " + text, "gray"))
            return True
        if st.prose and text.startswith(st.prose):
            new = text[len(st.prose):]
        elif not st.prose:
            new = text
            self.out("", end="")
        else:
            new = ""                      # 重新解析改了已输出的部分：不回头改，接着写后面的
        if new and not settled:
            self.activity = "正在回复…"
        if new:
            self.out(_prose_fmt(new, at_line_start=(not st.prose or st.prose.endswith("\n"))), end="")
            st.prose = text
        if settled:
            self.out("")
            return True
        return False

    # ---------------- 过程组：思考 + 工具 + Python ----------------
    def _exec(self, st, i, b, settled, history):
        rows = b.get("tools") or []
        seen = st.tools.setdefault(i, {})
        for n, r in enumerate(rows):
            state = r.get("state")
            name = r.get("name") or ""
            if state == "think":
                if r.get("time") in ("", "…") and not history:
                    self.activity = "思考中…"
                if r.get("time") not in ("", "…") and n not in seen:
                    seen[n] = "done"
                    if history:
                        continue
                    pre = r.get("arg") or ""
                    self.out(c("  ✻ 思考 %s%s" % (r.get("time"), ("  " + clip(pre, width() - 20)) if pre else ""), "gray"))
                    if self.verbose and r.get("detail"):
                        self.out(c(indent(clip(r["detail"], 1200), "    "), "gray"))
                continue
            if state == "run":
                if not history:
                    self.activity = "正在运行 %s…" % name
                if n not in seen and (r.get("t0") or history):
                    seen[n] = "started"
                    self.out(c("  ● ", "accent") + c(name, "bold") + c(self._arg(r), "gray"))
                continue
            if seen.get(n) == "done":
                continue
            if n not in seen:
                self.out(c("  ● ", "accent") + c(name, "bold") + c(self._arg(r), "gray"))
            seen[n] = "done"
            self._result(r)
        shells = b.get("shells") or []
        done_sh = st.shells.get(i, 0)
        for s in shells[done_sh:]:
            if self.verbose or not s.get("success", True):
                code = str(s.get("code") or "")
                self.out(c(indent(clip_lines(code, 12), "    │ "), "gray"))
                out = str((s.get("error") or s.get("output")) or "").strip()
                if out:
                    self.out(c(indent(clip_lines(out, 8), "    ⎿ "), "red" if not s.get("success", True) else "gray"))
        st.shells[i] = len(shells)
        if not settled:
            return False
        return all(seen.get(n) == "done" or (r.get("state") == "think") for n, r in enumerate(rows))

    @staticmethod
    def _arg(r):
        a = str(r.get("arg") or "").strip()
        return "(" + clip(a, max(20, width() - len(str(r.get("name") or "")) - 12)) + ")" if a else ""

    def _result(self, r):
        state = r.get("state")
        detail = str(r.get("detail") or "").strip()
        icon, style = {"ok": ("✓", "green"), "warn": ("✗", "red"), "stopped": ("■", "yellow")}.get(state, ("·", "gray"))
        first = detail.splitlines()[0] if detail else ""
        line = c("    ⎿ ", "gray") + c(icon + " ", style) + c(clip(first, width() - 10), "gray" if state == "ok" else style)
        self.out(line)
        if self.verbose and detail and "\n" in detail:
            self.out(c(indent(clip_lines("\n".join(detail.splitlines()[1:]), TOOL_DETAIL_LINES), "      "), "gray"))

    # ---------------- 会原地更新的卡片 ----------------
    def _todo(self, st, i, b):
        items = b.get("items") or []
        sig = json.dumps(items, ensure_ascii=False, sort_keys=True)
        if st.seen.get(i) == sig:
            return
        st.seen[i] = sig
        done = sum(1 for it in items if it.get("status") in ("done", "completed"))
        self.out(c("  ☐ 待办 %d/%d" % (done, len(items)), "bold"))
        for it in items:
            s = it.get("status")
            mark = {"done": c("✓", "green"), "completed": c("✓", "green"), "in_progress": c("▸", "accent"),
                    "running": c("▸", "accent"), "error": c("✗", "red")}.get(s, c("○", "gray"))
            text = str(it.get("text") or "")
            self.out("    %s %s" % (mark, c(text, "gray") if s in ("done", "completed") else text))

    def _live_update(self, st, i, b):
        k = b.get("kind")
        if k == "todo":
            self._todo(st, i, b)
        elif k == "meshy" and not b.get("done"):
            sig = "%s|%d" % (b.get("stage"), int(float(b.get("progress") or 0)) // 25)
            if st.seen.get(i) != sig:
                st.seen[i] = sig
                self.out(c("  ◆ Meshy %s %s %d%%" % (b.get("tool") or "", b.get("stage") or b.get("status") or "",
                                                     int(float(b.get("progress") or 0))), "gray"))
        elif k == "meshy" and b.get("done") and st.seen.get(i) != "done":
            st.seen[i] = "done"
            self._meshy_done(b)

    def _meshy_done(self, b):
        ok = b.get("ok", True) and not b.get("stopped")
        self.out(c("  ◆ Meshy %s " % (b.get("tool") or ""), "bold") +
                 c(("✓ " if ok else "✗ ") + str(b.get("summary") or ""), "green" if ok else "red"))
        for im in b.get("images") or []:
            src = im.get("src") or im.get("url") if isinstance(im, dict) else im
            if src:
                self.out(c("    ▣ ", "gray") + file_path_of(src))
        if b.get("thumb"):
            self.out(c("    ▣ ", "gray") + file_path_of(b["thumb"]))

    def _nodeops(self, ops, history):
        for op in ops:
            badge = str(op.get("badge") or "")
            style = "green" if badge.startswith("+") else "red" if badge.startswith("-") else "yellow"
            text = op.get("text") or ""
            if badge == "~":
                text = "%s: %s → %s" % (text, op.get("old", ""), op.get("new", ""))
            elif text == "nodes created":
                text = "创建了节点"
            elif text == "nodes deleted":
                text = "删除了节点"
            oid = op.get("opId")
            tail = "" if history or not oid else c("  #%s" % oid, "gray")
            self.out("  " + c(badge or "·", style, "bold") + " " + text + c("  " + clip(op.get("paths") or "", width() - 30), "gray") + tail)

    # ---------------- 交互卡片 ----------------
    def _confirm(self, b, history):
        state = b.get("state", "pending")
        cid = b.get("cid")
        if state != "pending" or history:
            if history:
                self.out(c("  ? 确认 %s：%s" % (b.get("name"), state), "gray"))
            return True
        if cid in self.asked:
            return False
        self.asked.add(cid)
        self.on_interact("confirm", b)
        return False

    def _askq(self, b, history):
        state = b.get("state", "pending")
        qid = b.get("qid")
        if state != "pending" or history:
            if history:
                for q in b.get("questions") or []:
                    self.out(c("  ? " + str(q.get("question") or q.get("prompt") or ""), "gray"))
            return True
        if qid in self.asked:
            return False
        self.asked.add(qid)
        self.on_interact("askq", b)
        return False

    @staticmethod
    def _plan_sig(p):
        return json.dumps([p.get("status"), p.get("revision"),
                           [(s.get("id"), s.get("status")) for s in p.get("steps") or []]], ensure_ascii=False)

    def _plan(self, idx, p, history):
        sig = self._plan_sig(p)
        old = self.plan_seen.get(idx)
        if old == sig:
            return
        first = old is None or json.loads(old)[1] != p.get("revision")
        self.plan_seen[idx] = sig
        steps = p.get("steps") or []
        if first:
            self.out("")
            self.out(c("  ▤ 计划：", "accent", "bold") + c(str(p.get("title") or ""), "bold") +
                     c("  " + str(p.get("badge") or ""), "gray"))
            if p.get("overview"):
                self.out(indent(str(p["overview"]), "    "))
            for n, s in enumerate(steps, 1):
                self.out("    %s %s" % (c("%d." % n, "gray"), s.get("title") or s.get("label") or s.get("id")))
                if s.get("description") and self.verbose:
                    self.out(c(indent(s["description"], "       "), "gray"))
            if not history and p.get("status") not in ("done",) and all(s.get("status") == "pending" for s in steps):
                key = "plan:%s:%s" % (idx, p.get("revision"))
                if key not in self.asked:
                    self.asked.add(key)
                    self.on_interact("plan", {"row": idx, "payload": p})
            return
        if history:
            return
        for s in steps:
            st = s.get("status")
            if st in ("running", "done", "error"):
                key = "%s:%s:%s" % (idx, s.get("id"), st)
                if key in self.asked:
                    continue
                self.asked.add(key)
                icon = {"running": c("▸", "accent"), "done": c("✓", "green"), "error": c("✗", "red")}[st]
                summary = (" — " + clip(s.get("result_summary"), 80)) if st != "running" and s.get("result_summary") else ""
                self.out("  %s 计划步骤 %s%s" % (icon, s.get("title") or s.get("id"), c(summary, "gray")))


def _fmt_k(n):
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return "0"
    return "%.1fk" % (n / 1000.0) if n >= 1000 else str(n)


def clip_lines(text, n):
    lines = str(text or "").splitlines()
    if len(lines) <= n:
        return "\n".join(lines)
    return "\n".join(lines[:n] + ["… 还有 %d 行" % (len(lines) - n)])


def _prose_fmt(text, at_line_start):
    """正文：标题加粗，其余原样（终端里保留 Markdown 本身就足够好读）。"""
    out = []
    for k, ln in enumerate(text.split("\n")):
        start = at_line_start or k > 0
        if start and ln.lstrip().startswith("#"):
            out.append(c(ln.lstrip("# ").rstrip(), "bold"))
        else:
            out.append(ln)
    return "\n".join(out)
