# -*- coding: utf-8 -*-
"""把桌面版的对话行（WebBridge 的 rows / row 事件，与网页前端同一份数据）画到终端。

终端只能往下写，所以：
- 正文按整行输出（行内格式、表格要整行 / 整表到齐才排得对），代码块写完整后再整块输出；
- 工具行开始执行时打一行「◇ 工具名  参数」，结束时打「╰ ✓ 结果」，改了文件 / 节点代码的再接一块 diff；
- 思考结束后打一行摘要；节点改动、待办、计划、Meshy 进度各有自己的样式；
- 确认卡 / 提问卡 / 计划卡出现时交给 on_interact，由 App 在输入框上问用户。

视觉约定（配色见 term.PALETTE）：
    ▍ 你说的话（整行底色）
    ∴ 思考 1.2s  在想什么…
    ◇ 工具名  参数                       ← 蓝
      ╰ ✓ 结果 · 0.8s                     ← 成功青 / 失败玫瑰红 / 被拦截琥珀
    + 新建 /obj/geo1/box1                 ← 场景改动
"""

import json
import os
import time
from urllib.parse import unquote, urlparse

from . import mdterm
from .term import c, dwidth, indent, width

TOOL_DETAIL_LINES = 6
DIFF_LINES = 24          # 默认每块 diff 显示的行数，/diff 看完整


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


def one_line(text, n):
    """压成一行并按显示宽度截断（中文占两格）。"""
    return mdterm.fit(" ".join(str(text or "").split()), max(8, n))


def user_block(text):
    """用户说的话：左边一道紫色竖条 + 整行浅底色。"""
    W = max(20, width() - 1)
    out = []
    for ln in (str(text).splitlines() or [""]):
        body = mdterm.fit(ln.expandtabs(4), W - 3)
        out.append(c("▍", "violet", "bg:bg.user") + c(" " + body + " " * max(0, W - 2 - dwidth(body)), "text", "bold", "bg:bg.user"))
    return out


class RowState:
    def __init__(self):
        self.done = 0            # 已整块输出完的块数
        self.prose = ""          # 当前正在流式输出的正文块已收到的文字
        self.pend = ""           # 还没凑满一行的正文
        self.table = []          # 正在攒的表格行
        self.fence = None        # 正文里未闭合的 ``` 代码段语言（None = 不在代码段里）
        self.fence_n = 0
        self.tools = {}          # exec 块下标 -> {行号: "started"|"done"}
        self.shells = {}         # exec 块下标 -> 已输出的 python / shell 下标集合
        self.wait = {}           # exec 块下标 -> 结果已出、代码还没输出的 execute_python / execute_shell
        self.seen = {}           # 块下标 -> 上次输出时的签名（todo / meshy / 计划等会原地更新的块）
        self.footer = False
        self.undo_hint = False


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
        self.diffs = []                  # 本次运行里出现过的 diff：[(路径, diff 文本)]，/diff 查看
        self._tag = None                 # 上一行输出是什么（工具结果紧跟在自己那行下面时不用再写工具名）

    def w(self, text="", tag=None):
        self._tag = tag
        self.out(text)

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
        self.w("")
        for ln in user_block(text):
            self.w(ln)
        for im in p.get("images") or []:
            self.w("  " + c("▣ ", "violet") + c(file_path_of(im), "gray"))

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
            st.prose, st.pend, st.table, st.fence = "", "", [], None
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
            bits.append(_fmt_secs(p["duration_s"]))
        if p.get("tool_calls"):
            bits.append("%d 个工具" % p["tool_calls"])
        if p.get("turn_tokens"):
            bits.append("%s tokens" % _fmt_k(p["turn_tokens"]))
        if bits:
            self.w(c("  ◦ " + " · ".join(bits), "faint"))

    def _block(self, st, i, b, settled, history):
        """输出第 i 块。返回 True = 这块已经完全输出（之后不再看它）。"""
        k = b.get("kind")
        if k == "prose":
            return self._prose(st, b, settled)
        if k == "code":
            if not settled:
                return False
            for ln in mdterm.code_block(b.get("code"), b.get("lang") or ""):
                self.w(ln)
            return True
        if k == "exec":
            return self._exec(st, i, b, settled, history)
        if k in ("thinking", "thinking_group"):
            if settled and self.verbose:
                self.w(c(indent(one_line(b.get("text") or "", 400), "  ∴ "), "faint", "italic"))
            return settled
        if k == "todo":
            self._todo(st, i, b)
            return True
        if k in ("nodeop", "nodeop_group"):
            if not settled:
                return False
            self._nodeops(st, b.get("ops") or [b], history)
            return True
        if k == "image":
            self.w("  " + c("▣ 图片  ", "violet") + c(file_path_of(b.get("src")), "gray"))
            return True
        if k == "video":
            what = "图片序列" if b.get("seq") else "视频"
            self.w("  " + c("▶ %s  " % what, "violet") + c(str(b.get("src") or ""), "gray"))
            return True
        if k == "concept":
            for im in b.get("images") or []:
                self.w("  " + c("▣ ", "violet") + c(file_path_of(im.get("src") if isinstance(im, dict) else im), "gray"))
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
            self.w(c("  ⟳ 上下文已压缩  ", "gray") + c(_fmt_k(b.get("before_tokens")), "rose") + c(" → ", "faint")
                   + c(_fmt_k(b.get("after_tokens")), "teal") + c(" tokens", "gray"))
            return True
        if k == "steer":
            if history:
                self.w(c("  ↳ 运行中补充：", "gray") + str(b.get("text") or ""))
            return True
        if k in ("queued", "planstream"):
            return settled
        return settled

    # ---------------- 正文 ----------------
    def _prose(self, st, b, settled):
        text = str(b.get("md") or "")
        notice = b.get("notice")
        if notice:
            if not settled:
                return False
            if notice == "error":
                self.w("")
                self.w(c("  ✕ ", "rose", "bold") + c(mdterm.no_emoji(text), "rose"))
                if b.get("hint"):
                    self.w(c("    " + str(b["hint"]), "amber"))
            else:
                self.w(c("  ■ " + text, "gray"))
            return True
        if st.prose and text.startswith(st.prose):
            new = text[len(st.prose):]
        elif not st.prose:
            new = text
            if text.strip():
                self.w("")
        else:
            new = ""                      # 重新解析改了已输出的部分：不回头改，接着写后面的
        if new and not settled:
            self.activity = "正在回复…"
        if new:
            st.prose = text
            st.pend += new
            *lines, st.pend = st.pend.split("\n")
            for ln in lines:
                self._prose_line(st, ln)
        if settled:
            if st.pend:
                self._prose_line(st, st.pend)
                st.pend = ""
            self._flush_table(st)
            if st.fence is not None:
                self.w(c("  ╰" + "─" * 20, "faint"))
                st.fence = None
            return True
        return False

    def _prose_line(self, st, ln):
        if ln.lstrip().startswith("```"):
            self._flush_table(st)
            if st.fence is None:
                st.fence, st.fence_n = ln.strip()[3:].strip(), 0
                self.w("  " + c("╭─ ", "faint") + c(st.fence or "code", "gray"))
            else:
                st.fence = None
                self.w("  " + c("╰" + "─" * 20, "faint"))
            return
        if st.fence is not None:
            st.fence_n += 1
            self.w("  " + c("│ ", "faint") + mdterm.highlight(ln.expandtabs(4), st.fence))
            return
        if mdterm.is_table_line(ln):
            st.table.append(ln)
            return
        self._flush_table(st)
        self.w(mdterm.line(ln))

    def _flush_table(self, st):
        if st.table:
            for ln in mdterm.table(st.table):
                self.w(ln)
            st.table = []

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
                    head = "  ∴ 思考 %s" % r.get("time")
                    self.w(c(head, "faint") + (c("  " + one_line(pre, width() - dwidth(head) - 4), "faint", "italic") if pre else ""))
                    if self.verbose and r.get("detail"):
                        self.w(c(indent(one_line(r["detail"], 1200), "    "), "faint", "italic"))
                continue
            if state == "run":
                if not history:
                    self.activity = "运行 %s" % name
                if n not in seen and (r.get("t0") or history):
                    seen[n] = "started"
                    self._tool_head(i, n, r)
                continue
            if seen.get(n) == "done":
                continue
            if n not in seen:
                self._tool_head(i, n, r)
            seen[n] = "done"
            self._result(i, n, r, history)
            if name in ("execute_python", "execute_shell"):
                st.wait.setdefault(i, []).append(name)
                self._drain_shells(st, i, b)
        self._drain_shells(st, i, b)
        if not settled:
            return False
        return all(seen.get(n) == "done" or (r.get("state") == "think") for n, r in enumerate(rows))

    def _drain_shells(self, st, i, b):
        """execute_python / execute_shell 的代码和输出（shells）接在它自己那行结果下面；
        代码比结果晚一点到时，等它到了再补上。"""
        shells = b.get("shells") or []
        used = st.shells.setdefault(i, set())
        waiting = st.wait.get(i) or []
        while waiting:
            k = next((k for k, s in enumerate(shells) if k not in used
                      and (s.get("shellKind") or s.get("kind")) == waiting[0]), None)
            if k is None:
                return
            used.add(k)
            waiting.pop(0)
            self._shell(shells[k])

    def _shell(self, s):
        """失败的（或 /verbose 时所有的）Python / Shell：显示执行的代码，多行输出另外列出。"""
        failed = not s.get("success", True)
        if not (self.verbose or failed):
            return
        lang = "python" if (s.get("shellKind") or s.get("kind") or "execute_python") == "execute_python" else "shell"
        for ln in mdterm.code_block(s.get("code"), lang, max_lines=None if self.verbose else 10, indent="      "):
            self.w(ln)
        out = str((s.get("error") or s.get("output")) or "").strip()
        if out and (self.verbose or "\n" in out):
            self.w(c(indent(clip_lines(mdterm.no_emoji(out), 8), "        "), "rose" if failed else "gray"))

    def _tool_head(self, i, n, r):
        name = str(r.get("name") or "")
        arg = str(r.get("arg") or "").strip()
        room = width() - dwidth(name) - 10
        line = "  " + c("◇ ", "blue") + c(name, "bold", "blue")
        if arg:
            line += "  " + c(one_line(arg, room), "gray")
        self.w(line, tag=(i, n))

    def _result(self, i, n, r, history):
        state = r.get("state")
        detail = mdterm.no_emoji(str(r.get("detail") or "").strip())
        first = detail.splitlines()[0].lstrip("#").strip() if detail else ""
        if "安全拦截" in first:
            icon, style = "⊘", "amber"
            first = "已拦截 · " + first.split("安全拦截", 1)[1].lstrip(":： ")
        elif state == "ok":
            icon, style = "✓", "teal"
        elif state == "stopped":
            icon, style = "■", "amber"
        elif "正忙" in first or "busy" in first.lower():
            icon, style = "◷", "amber"
        else:
            icon, style = "✕", "rose"
        lead = "    " + c("╰ ", "faint")
        if self._tag != (i, n):                # 中间插了别的输出：带上工具名，看得出是谁的结果
            lead += c(str(r.get("name") or "") + " ", "blue")
        secs = ""
        if not history and r.get("t0"):
            dt = time.time() - float(r["t0"])
            if dt >= 1.0:
                secs = c("  " + _fmt_secs(dt), "faint")
        room = width() - 12 - dwidth(str(r.get("name") or "")) - 8
        self.w(lead + c(icon + " ", style, "bold") + c(one_line(first, room), "gray" if state == "ok" else style) + secs)
        if self.verbose and detail and "\n" in detail:
            self.w(c(indent(clip_lines("\n".join(detail.splitlines()[1:]), TOOL_DETAIL_LINES), "      "), "gray"))
        d = r.get("diff")
        if isinstance(d, dict) and d.get("text"):
            self.diffs.append((str(d.get("path") or ""), str(d["text"])))
            lines, _, _ = mdterm.diff_block(d.get("path") or "", d["text"],
                                            max_lines=None if self.verbose else DIFF_LINES, indent="      ")
            for ln in lines:
                self.w(ln)

    def show_diffs(self, n=1):
        """/diff：完整显示最近 n 处改动。"""
        if not self.diffs:
            self.w(c("  这次运行里还没有改过文件或节点代码。", "gray"))
            return
        for path, text in self.diffs[-n:]:
            lines, _, _ = mdterm.diff_block(path, text, max_lines=None, indent="  ")
            for ln in lines:
                self.w(ln)

    # ---------------- 会原地更新的卡片 ----------------
    def _todo(self, st, i, b):
        items = b.get("items") or []
        sig = json.dumps(items, ensure_ascii=False, sort_keys=True)
        if st.seen.get(i) == sig:
            return
        st.seen[i] = sig
        done = sum(1 for it in items if it.get("status") in ("done", "completed"))
        self.w("  " + c("☰ 待办  ", "violet", "bold") + c("%d/%d  " % (done, len(items)), "gray")
               + mdterm.bar(done / max(1, len(items)), n=min(12, max(4, len(items) * 2)), on="teal"))
        for it in items:
            s = it.get("status")
            text = str(it.get("text") or "")
            if s in ("done", "completed"):
                self.w("     " + c("✓ ", "teal") + c(text, "faint", "strike"))
            elif s in ("in_progress", "running"):
                self.w("     " + c("▸ ", "blue", "bold") + c(text, "text", "bold"))
            elif s == "error":
                self.w("     " + c("✕ ", "rose") + c(text, "rose"))
            else:
                self.w("     " + c("○ ", "faint") + c(text, "gray"))

    def _live_update(self, st, i, b):
        k = b.get("kind")
        if k == "todo":
            self._todo(st, i, b)
        elif k == "meshy" and not b.get("done"):
            pct = int(float(b.get("progress") or 0))
            sig = "%s|%d" % (b.get("stage"), pct // 20)
            if st.seen.get(i) != sig:
                st.seen[i] = sig
                self.w("  " + c("◆ Meshy ", "violet", "bold") + c(str(b.get("tool") or "") + "  ", "blue")
                       + c(str(b.get("stage") or b.get("status") or "") + "  ", "gray")
                       + mdterm.bar(pct / 100.0, n=12) + c(" %d%%" % pct, "gray"))
        elif k == "meshy" and b.get("done") and st.seen.get(i) != "done":
            st.seen[i] = "done"
            self._meshy_done(b)

    def _meshy_done(self, b):
        ok = b.get("ok", True) and not b.get("stopped")
        self.w("  " + c("◆ Meshy ", "violet", "bold") + c(str(b.get("tool") or "") + "  ", "blue")
               + c(("✓ " if ok else "✕ ") + str(b.get("summary") or ""), "teal" if ok else "rose"))
        for im in b.get("images") or []:
            src = im.get("src") or im.get("url") if isinstance(im, dict) else im
            if src:
                self.w("    " + c("▣ ", "violet") + c(file_path_of(src), "gray"))
        if b.get("thumb"):
            self.w("    " + c("▣ ", "violet") + c(file_path_of(b["thumb"]), "gray"))

    def _nodeops(self, st, ops, history):
        for op in ops:
            badge = str(op.get("badge") or "")
            text = str(op.get("text") or "")
            paths = str(op.get("paths") or "")
            if badge.startswith("+"):
                sym, label, col = c("+", "teal", "bold"), "新建" if text in ("nodes created", "") else text, "teal"
            elif badge.startswith("-"):
                sym, label, col = c("−", "rose", "bold"), "删除" if text in ("nodes deleted", "") else text, "rose"
            else:
                sym, label, col = c("~", "amber", "bold"), text, "amber"
            line = "  " + sym + " " + c(label, col)
            if badge == "~" and ("old" in op or "new" in op):
                line += "  " + c(one_line(op.get("old", ""), 30), "rose", "strike") + c(" → ", "faint") \
                    + c(one_line(op.get("new", ""), 40), "teal")
            if paths:
                line += "  " + c(one_line(paths, max(20, width() - dwidth(line) - 16)), "gray")
            oid = op.get("opId")
            if oid and not history:
                line += c("  #%s" % oid, "faint")
            self.w(line)
        if not history and not st.undo_hint and any(op.get("opId") for op in ops):
            st.undo_hint = True
            self.w(c("    /undo 撤销这些改动 · /keep 保留", "faint"))

    # ---------------- 交互卡片 ----------------
    def _confirm(self, b, history):
        state = b.get("state", "pending")
        cid = b.get("cid")
        if state != "pending" or history:
            if history:
                self.w(c("  ? 确认 %s：%s" % (b.get("name"), state), "gray"))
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
                    self.w(c("  ? " + str(q.get("question") or q.get("prompt") or ""), "gray"))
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
            self.w("")
            self.w("  " + c("╭ ", "violet") + c("计划  ", "violet", "bold") + c(str(p.get("title") or ""), "text", "bold")
                   + c("  " + str(p.get("badge") or ""), "gray"))
            if p.get("overview"):
                for ln in str(p["overview"]).splitlines():
                    self.w("  " + c("│ ", "violet") + c(ln, "gray"))
            for n, s in enumerate(steps, 1):
                self.w("  " + c("│ ", "violet") + c("%2d " % n, "blue") + c(s.get("title") or s.get("label") or s.get("id"), "text"))
                if s.get("description") and self.verbose:
                    for ln in str(s["description"]).splitlines():
                        self.w("  " + c("│    ", "violet") + c(ln, "faint"))
            self.w("  " + c("╰", "violet"))
            if not history and p.get("status") not in ("done",) and all(s.get("status") == "pending" for s in steps):
                key = "plan:%s:%s" % (idx, p.get("revision"))
                if key not in self.asked:
                    self.asked.add(key)
                    self.on_interact("plan", {"row": idx, "payload": p})
            return
        if history:
            return
        total = len(steps)
        for n, s in enumerate(steps, 1):
            st = s.get("status")
            if st in ("running", "done", "error"):
                key = "%s:%s:%s" % (idx, s.get("id"), st)
                if key in self.asked:
                    continue
                self.asked.add(key)
                icon = {"running": c("▸", "blue", "bold"), "done": c("✓", "teal"), "error": c("✕", "rose")}[st]
                summary = ("  " + one_line(s.get("result_summary"), 80)) if st != "running" and s.get("result_summary") else ""
                self.w("  %s %s %s%s" % (icon, c("步骤 %d/%d" % (n, total), "gray"),
                                         c(s.get("title") or s.get("id"), "text", "bold" if st == "running" else "text"),
                                         c(summary, "faint")))


def _fmt_k(n):
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return "0"
    return "%.1fk" % (n / 1000.0) if n >= 1000 else str(n)


def _fmt_secs(s):
    try:
        s = float(s)
    except (TypeError, ValueError):
        return str(s)
    if s < 60:
        return "%.1fs" % s
    m, sec = divmod(int(round(s)), 60)
    return "%d 分 %02d 秒" % (m, sec)


def clip_lines(text, n):
    lines = str(text or "").splitlines()
    if len(lines) <= n:
        return "\n".join(lines)
    return "\n".join(lines[:n] + ["… 还有 %d 行" % (len(lines) - n)])
