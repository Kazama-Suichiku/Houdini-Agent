# -*- coding: utf-8 -*-
"""预测下一句（输入框占位符里的灰字）：回合正常结束后在后台生成，用户一打字 / 发消息就失效。

生成：core/prompt_suggestion 的指令 + 这段对话的系统提示、历史和工具（前缀一致，命中提示缓存），
不准调工具、不开思考、最多 60 token。采纳 = 发出的正好是这句；连续没采纳会降低频率。
"""

from __future__ import annotations

import copy
import re
import threading
import time

from PySide6.QtCore import QSettings, Slot

from houdini_agent.core import prompt_suggestion as ps


from houdini_agent.core import session_title as _title


class ControllerSuggestMixin:
    # 信号与属性（promptSuggestion / promptSuggestionEnabled）声明在 Controller 上（Qt 要求在 QObject 类里）

    def _suggest_init(self):
        self._suggest_text = ""
        self._suggest_gen = 0               # 每次失效 +1：过期的生成结果直接丢掉
        self._suggest_state = {"unused": 0, "eligible": 0, "shown_at": 0.0}
        v = QSettings("HoudiniAI", "Assistant").value("prompt_suggestion", True)
        self._suggest_enabled = str(v).lower() not in ("false", "0")
        self._sigSuggest.connect(self._ui_suggest)
        self._sigTitle.connect(self._ui_title)

    @Slot(bool)
    def setPromptSuggestionEnabled(self, on):
        self._suggest_enabled = bool(on)
        QSettings("HoudiniAI", "Assistant").setValue("prompt_suggestion", self._suggest_enabled)
        self.promptSuggestionEnabledChanged.emit()
        if not on:
            self._suggest_clear()

    @Slot()
    def dismissSuggestion(self):
        """用户开始打别的字：当前预测作废。"""
        self._suggest_clear()

    def _suggest_clear(self):
        self._suggest_gen += 1
        if self._suggest_text:
            self._suggest_text = ""
            self.promptSuggestionChanged.emit()

    def _suggest_on_send(self, text):
        """发消息时记一次采纳 / 没采纳，然后清掉。"""
        sug = self._suggest_text
        if sug:
            hit = text.strip() == sug.strip()
            st = self._suggest_state
            st["unused"] = 0 if hit else st["unused"] + 1
            self._suggest_log("accepted" if hit else "ignored", ms=int((time.time() - st["shown_at"]) * 1000))
        self._suggest_clear()

    def _suggest_log(self, outcome, **kw):
        try:
            from houdini_agent.utils import agent_events
            agent_events.log_event("prompt_suggestion", outcome=outcome, model=self._model_name, **kw)
        except Exception:
            pass

    # ---- 生成 ----
    def _suggest_after_turn(self):
        """_ui_done 在一轮正常结束（无错误、未停止、没有排队消息要发）时调用。"""
        self._suggest_clear()
        sess = self._session
        if not self._suggest_enabled or sess is None or self._running or not self._provider:
            return
        if getattr(self, "_pending_plan_confirm", False) or getattr(self, "_plan_phase", "") == "awaiting":
            return self._suggest_log("suppressed", reason="plan_pending")
        hist = list(getattr(sess, "history", []) or [])
        why = ps.skip_reason(hist, self._suggest_state)
        if why:
            return self._suggest_log("suppressed", reason=why)
        gen = self._suggest_gen
        model, provider = self._model_name, self._provider
        if self._is_custom_key(provider):
            self._apply_custom_provider(self._custom_provider(provider))
            provider = "custom"
        sys_ctx = getattr(sess, "_sys_ctx", None)
        try:
            msgs = sess.build_messages(sys_ctx if sys_ctx is not None else sess.context_block(self._memory_enabled))
        except Exception as e:
            return self._suggest_log("suppressed", reason="build_failed", error=str(e)[:200])
        msgs = copy.deepcopy(msgs) + [{"role": "user", "content": ps.PROMPT}]
        tools = self._active_tools_for_context() or None

        def work():
            chunks, err, used_tool = [], "", False
            try:
                for ch in sess.client.chat_stream(messages=msgs, model=model, provider=provider, temperature=0.3,
                                                  max_tokens=ps.MAX_TOKENS, tools=tools,
                                                  tool_choice="none" if tools else None, enable_thinking=False):
                    if gen != self._suggest_gen:
                        return                      # 用户已经开始打字 / 发了消息
                    if not isinstance(ch, dict):
                        continue
                    t = ch.get("type")
                    if t == "content":
                        chunks.append(ch.get("content", ""))
                    elif t in ("tool_call", "tool_calls", "tool_call_delta"):
                        used_tool = True
                        break
                    elif t == "error":
                        err = str(ch.get("error") or "")
                        break
            except Exception as e:
                err = str(e)
            if err:
                return self._suggest_log("error", error=err[:200])
            if used_tool:
                return self._suggest_log("suppressed", reason="tool_call")
            text = ps.clean("".join(chunks))
            why = ps.reject_reason(text)
            if why:
                return self._suggest_log("suppressed", reason=why, text=text[:100])
            self._sigSuggest.emit(text, gen)

        threading.Thread(target=work, daemon=True).start()

    # ---- 对话标题 ----
    def _title_start(self, sess, text):
        """第一条消息：先用开头几个字占位，后台让模型起标题（见 core.session_title）。"""
        hold = _title.placeholder(text)
        sess["title"] = hold
        self.sessionsChanged.emit()
        backend = self._session
        if backend is None or not self._provider:
            return
        model, provider = self._model_name, self._provider
        if self._is_custom_key(provider):
            self._apply_custom_provider(self._custom_provider(provider))
            provider = "custom"
        from houdini_agent.core.app_tools.subagent import _new_client
        client = _new_client(backend.client)
        client._stop_event = threading.Event()   # 停止这一轮不打断起标题
        sid = sess["id"]

        def work():
            try:
                title = _title.generate(client, text, model, provider)
            except Exception as e:
                print("[title] 生成失败:", e)
                return
            if title:
                self._sigTitle.emit(sid, hold, title)

        threading.Thread(target=work, name="session-title", daemon=True).start()

    @Slot(str, str, str)
    def _ui_title(self, sid, hold, title):
        s = next((x for x in self._sessions if x["id"] == sid), None)
        if s is None or s.get("title") != hold:
            return          # 会话已删除，或用户这期间改过名
        s["title"] = title
        self.sessionsChanged.emit()
        self._save_all()

    @Slot(str, int)
    def _ui_suggest(self, text, gen):
        if gen != self._suggest_gen or self._running:
            return
        self._suggest_text = re.sub(r"\s+", " ", text).strip()
        self._suggest_state["shown_at"] = time.time()
        self._suggest_log("shown", text=self._suggest_text)
        self.promptSuggestionChanged.emit()
