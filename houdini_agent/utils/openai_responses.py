# -*- coding: utf-8 -*-
"""OpenAI Responses 接口（/v1/responses）与 Chat Completions 格式互转。

GPT-5.4 起，Chat Completions 带工具时只接受 reasoning_effort=none（否则 HTTP 400），
推理 + 工具调用必须走 Responses。程序内部统一用 Chat Completions 的消息格式，
只在发请求 / 读回复这两步转换。
"""
import re
from typing import Any, Dict, List

DONE = "[DONE]"
_GPT_VERSION = re.compile(r"^gpt-(\d+)(?:\.(\d+))?")


def _bare(model: str) -> str:
    low = str(model or "").lower().split("/")[-1]
    return low.split(":")[1] if low.startswith("ft:") and ":" in low[3:] else low


def is_reasoning(model: str) -> bool:
    """o 系列与 GPT-5 起的推理模型：接受 reasoning 参数、不接受 temperature。"""
    m = _bare(model)
    if re.match(r"^o\d", m):
        return True
    v = _GPT_VERSION.match(m)
    return bool(v) and int(v.group(1)) >= 5 and "-chat" not in m


def _wants_phase(model: str) -> bool:
    """GPT-5.4 起：回传助手消息要标明是中途说明还是最终回答，否则模型容易提前收尾。"""
    v = _GPT_VERSION.match(_bare(model))
    return bool(v) and (int(v.group(1)), int(v.group(2) or 0)) >= (5, 4)


def _parts(content: Any) -> Any:
    if not isinstance(content, list):
        return content or ""
    out = []
    for p in content:
        if isinstance(p, str):
            out.append({"type": "input_text", "text": p})
        elif isinstance(p, dict) and p.get("type") == "image_url":
            img = p.get("image_url")
            img = img if isinstance(img, dict) else {"url": img}
            part = {"type": "input_image", "image_url": img.get("url")}
            if img.get("detail"):
                part["detail"] = img["detail"]
            out.append(part)
        elif isinstance(p, dict) and p.get("type") == "text":
            out.append({"type": "input_text", "text": p.get("text") or ""})
    return out


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "".join(p if isinstance(p, str) else str(p.get("text") or "") for p in content)
    return content or ""


def to_input(messages: List[Dict[str, Any]], model: str) -> List[Dict[str, Any]]:
    phase = _wants_phase(model)
    out: List[Dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        if role == "tool":
            out.append({"type": "function_call_output", "call_id": m.get("tool_call_id") or "",
                        "output": _parts(m.get("content"))})
        elif role == "assistant":
            text, calls = _text(m.get("content")), m.get("tool_calls") or []
            if not text and not calls:
                continue
            # 本轮前面的推理：和它产生的工具调用一起带回去，模型接着想而不是从头想
            out.extend(b for b in m.get("_thinking_blocks") or [] if b.get("type") == "reasoning")
            if text:
                item = {"role": "assistant", "content": text}
                if phase:
                    item["phase"] = "commentary" if calls else "final_answer"
                out.append(item)
            for c in calls:
                fn = c.get("function") or {}
                out.append({"type": "function_call", "call_id": c.get("id") or "",
                            "name": fn.get("name") or "", "arguments": fn.get("arguments") or "{}"})
        else:
            out.append({"role": "developer" if role == "system" else "user", "content": _parts(m.get("content"))})
    return out


def to_payload(chat: Dict[str, Any], summary: bool) -> Dict[str, Any]:
    """Chat Completions 请求体 → Responses 请求体。summary：要不要推理摘要（显示思考过程用）。"""
    model = chat["model"]
    out: Dict[str, Any] = {"model": model, "input": to_input(chat["messages"], model), "store": False}
    if chat.get("stream"):
        out["stream"] = True
    if is_reasoning(model):
        effort = chat.get("reasoning_effort")
        reasoning = {"effort": effort} if effort else {}
        if summary and effort != "none":
            reasoning["summary"] = "auto"
        if reasoning:
            out["reasoning"] = reasoning
        out["include"] = ["reasoning.encrypted_content"]
    elif chat.get("temperature") is not None:
        out["temperature"] = chat["temperature"]
    if chat.get("max_tokens"):
        out["max_output_tokens"] = max(16, int(chat["max_tokens"]))
    fmt = chat.get("response_format")
    if fmt:
        out["text"] = {"format": {"type": "json_schema", **fmt["json_schema"]}
                       if fmt.get("type") == "json_schema" else fmt}
    if chat.get("tools"):
        out["tools"] = [{"type": "function", "strict": False,
                         **{k: v for k, v in (t.get("function") or {}).items() if k != "strict"}}
                        for t in chat["tools"]]
        choice = chat.get("tool_choice") or "auto"
        if isinstance(choice, dict):
            choice = {"type": "function", "name": (choice.get("function") or {}).get("name")}
        out["tool_choice"] = choice
    return out


def _usage(u: Any) -> Dict[str, Any]:
    u = u or {}
    return {"prompt_tokens": u.get("input_tokens") or 0, "completion_tokens": u.get("output_tokens") or 0,
            "total_tokens": u.get("total_tokens") or 0,
            "prompt_tokens_details": u.get("input_tokens_details") or {},
            "completion_tokens_details": u.get("output_tokens_details") or {}}


def _finish(resp: Dict[str, Any], has_calls: bool) -> str:
    if resp.get("status") == "incomplete":
        reason = (resp.get("incomplete_details") or {}).get("reason")
        return "length" if reason == "max_output_tokens" else (reason or "length")
    return "tool_calls" if has_calls else "stop"


def _error(err: Any) -> Dict[str, Any]:
    err = err if isinstance(err, dict) else {"message": str(err or "")}
    code, msg = str(err.get("code") or ""), str(err.get("message") or "未知错误")
    http = {"server_error": 500, "rate_limit_exceeded": 429}.get(code)
    return {"error": {"code": http, "message": msg} if http
            else {"message": f"{code}: {msg}" if code else msg}}


class StreamAdapter:
    """Responses 的流式事件 → Chat Completions 的流式 chunk（最后给出 DONE）。

    推理条目以 {"reasoning_item": {...}} 单独给出，供同一轮的后续请求带回。
    """

    def __init__(self):
        self._args = {}          # output_index -> 已收到参数增量
        self._has_text = False

    @staticmethod
    def _delta(**delta) -> Dict[str, Any]:
        return {"choices": [{"delta": delta}]}

    def feed(self, ev: Dict[str, Any]) -> list:
        kind = ev.get("type") or ""
        if kind in ("response.output_text.delta", "response.refusal.delta"):
            self._has_text = True
            return [self._delta(content=ev.get("delta") or "")]
        if kind in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta"):
            return [self._delta(reasoning_content=ev.get("delta") or "")]
        if kind == "response.reasoning_summary_part.added":
            return [self._delta(reasoning_content="\n\n")] if ev.get("summary_index") else []
        if kind == "response.function_call_arguments.delta":
            return self._call_args(ev.get("output_index", 0), ev.get("delta") or "")
        if kind == "response.output_item.added":
            item = ev.get("item") or {}
            if item.get("type") == "function_call":
                idx = ev.get("output_index", 0)
                self._args[idx] = False
                return [self._delta(tool_calls=[{"index": idx, "id": item.get("call_id") or "",
                                                 "function": {"name": item.get("name") or ""}}])]
            if item.get("type") == "message" and self._has_text:
                return [self._delta(content="\n\n")]
            return []
        if kind == "response.output_item.done":
            item, idx = ev.get("item") or {}, ev.get("output_index", 0)
            if item.get("type") == "function_call" and self._args.get(idx) is False:
                return self._call_args(idx, item.get("arguments") or "{}")
            if item.get("type") == "reasoning" and item.get("encrypted_content"):
                return [{"reasoning_item": {k: item[k] for k in ("id", "type", "summary", "encrypted_content")
                                            if k in item}}]
            return []
        if kind in ("response.completed", "response.incomplete"):
            resp = ev.get("response") or {}
            return [{"choices": [{"delta": {}, "finish_reason": _finish(resp, bool(self._args))}],
                     "usage": _usage(resp.get("usage"))}, DONE]
        if kind == "response.failed":
            return [_error((ev.get("response") or {}).get("error"))]
        if kind == "error" or (not kind and ev.get("error")):
            return [_error(ev.get("error") or ev)]
        return []

    def _call_args(self, idx: int, args: str) -> list:
        self._args[idx] = True
        return [self._delta(tool_calls=[{"index": idx, "function": {"arguments": args}}])]


def to_completion(resp: Dict[str, Any]) -> Dict[str, Any]:
    """非流式 Responses 回复 → Chat Completions 回复。"""
    texts, calls = [], []
    for item in resp.get("output") or []:
        if item.get("type") == "message":
            texts.append("".join(p.get("text") or p.get("refusal") or "" for p in item.get("content") or []))
        elif item.get("type") == "function_call":
            calls.append({"id": item.get("call_id") or "", "type": "function",
                          "function": {"name": item.get("name") or "", "arguments": item.get("arguments") or "{}"}})
    message: Dict[str, Any] = {"role": "assistant", "content": "\n\n".join(t for t in texts if t)}
    if calls:
        message["tool_calls"] = calls
    return {"choices": [{"message": message, "finish_reason": _finish(resp, bool(calls))}],
            "usage": _usage(resp.get("usage"))}
