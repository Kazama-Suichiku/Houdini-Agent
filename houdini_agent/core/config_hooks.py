# -*- coding: utf-8 -*-
"""配置式 Hooks（对齐 Claude Code settings.json 的 hooks）。

不写插件代码，只配一个 JSON 就能在工具调用前后跑外部命令：

  <用户数据目录>/hooks.json（utils/app_dirs）
  {
    "hooks": {
      "PreToolUse":  [{"matcher": "execute_shell|write_file", "command": "python C:/hooks/audit.py", "timeout": 30}],
      "PostToolUse": [{"matcher": ".*", "command": "..."}],
      "UserPromptSubmit": [{"command": "..."}],
      "Stop": [{"command": "..."}],
      "SessionStart": [{"command": "..."}]
    }
  }

协议（与 Claude Code 一致的子集）：
- 命令通过 stdin 收到一行 JSON：{"hook_event_name", "tool_name", "tool_input", "tool_response", "prompt", "hip"}
- 退出码 2 → 阻断（PreToolUse 拦下工具调用 / UserPromptSubmit 拦下提问 / Stop 不让回合结束、
  原因作为下一条消息交给模型继续；Stop 每回合最多连续阻止 3 次），stderr 作为原因
- 退出码 0 且 stdout 是 JSON：
    {"decision": "block", "reason": "..."}                       阻断
    {"updatedInput": {...}}                                      PreToolUse 改写工具参数
    {"additionalContext": "..."}                                 PostToolUse/UserPromptSubmit 追加上下文
  stdout 非 JSON 的纯文本：PostToolUse / UserPromptSubmit 作为 additionalContext
- 其它退出码：非阻断错误，只记日志
matcher 是对工具名的正则（全匹配语义用 ^...$ 自己写），缺省匹配全部。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from houdini_agent.utils.app_dirs import data_path
from typing import Any, Dict, List, Optional, Tuple

EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop", "SessionStart")

_cache: Dict[str, Any] = {"mtime": None, "path": None, "data": {}}
_lock = threading.Lock()


def config_path() -> Path:
    return data_path("hooks.json")


def _load() -> Dict[str, List[dict]]:
    """hooks.json 里的钩子 + 启用的插件带的钩子（插件的排在后面，命令在插件目录里运行）。"""
    from houdini_agent import plugins
    p = config_path()
    try:
        mt = p.stat().st_mtime
    except Exception:
        mt = None
    key = (mt, plugins.generation())
    with _lock:
        if _cache["path"] == str(p) and _cache["mtime"] == key:
            return _cache["data"]
        data: Dict[str, List[dict]] = {ev: [] for ev in EVENTS}
        if mt is not None:
            try:
                raw = json.loads(p.read_text(encoding="utf-8-sig"))
                hooks = raw.get("hooks", raw) if isinstance(raw, dict) else {}
                data = {ev: [h for h in (hooks.get(ev) or []) if isinstance(h, dict) and h.get("command")]
                        for ev in EVENTS}
            except Exception as e:
                print("[config_hooks] hooks.json 解析失败:", e)
        try:
            for ev, rows in plugins.hooks().items():
                if ev in data:
                    data[ev] = data[ev] + rows
        except Exception as e:
            print("[config_hooks] 插件钩子读取失败:", e)
        _cache.update(mtime=key, path=str(p), data=data)
        return data


def has_hooks(event: str) -> bool:
    return bool(_load().get(event))


def _matches(h: dict, tool_name: str) -> bool:
    m = str(h.get("matcher") or "").strip()
    if not m or m == "*":
        return True
    try:
        return re.search(m, tool_name or "") is not None
    except re.error:
        return m == tool_name


def _run(h: dict, payload: dict) -> Tuple[int, str, str]:
    timeout = float(h.get("timeout") or 30)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HAGENT_HOOK_EVENT": payload.get("hook_event_name", "")}
    if h.get("plugin"):
        env["PLUGIN_ROOT"] = env["CLAUDE_PLUGIN_ROOT"] = str(h.get("cwd") or "")
    kw = dict(shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
              cwd=str(h["cwd"]) if h.get("cwd") and os.path.isdir(str(h["cwd"])) else None)
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        proc = subprocess.run(h["command"], input=json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
                              timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return -1, "", "hook 超时（%ss）: %s" % (timeout, h["command"])
    except Exception as e:
        return -1, "", "hook 启动失败: %s" % e

    def dec(b):
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            return b.decode("mbcs" if sys.platform == "win32" else "latin-1", errors="replace")
    return proc.returncode, dec(proc.stdout or b"").strip(), dec(proc.stderr or b"").strip()


def _parse(out: str) -> Optional[dict]:
    if not out or not out.lstrip().startswith("{"):
        return None
    try:
        d = json.loads(out)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def pre_tool_use(tool_name: str, tool_input: dict, hip: str = "") -> Tuple[Optional[str], Optional[dict]]:
    """返回 (block_reason, updated_input)。"""
    hooks = [h for h in _load().get("PreToolUse", []) if _matches(h, tool_name)]
    updated = None
    for h in hooks:
        code, out, err = _run(h, {"hook_event_name": "PreToolUse", "tool_name": tool_name,
                                  "tool_input": updated or tool_input, "hip": hip})
        if code == 2:
            return (err or out or "被 PreToolUse hook 阻止"), None
        if code != 0:
            print("[config_hooks] PreToolUse 非阻断错误:", code, err[:300])
            continue
        d = _parse(out)
        if d:
            if str(d.get("decision", "")).lower() in ("block", "deny"):
                return str(d.get("reason") or "被 PreToolUse hook 阻止"), None
            ui = d.get("updatedInput") or (d.get("hookSpecificOutput") or {}).get("updatedInput")
            if isinstance(ui, dict):
                updated = ui
    return None, updated


def post_tool_use(tool_name: str, tool_input: dict, result: Any, hip: str = "") -> Optional[str]:
    """返回需要追加给模型的上下文（或 None）。"""
    hooks = [h for h in _load().get("PostToolUse", []) if _matches(h, tool_name)]
    notes = []
    for h in hooks:
        resp = result
        if isinstance(result, dict):
            resp = {k: v for k, v in result.items() if not str(k).startswith("_")}
        code, out, err = _run(h, {"hook_event_name": "PostToolUse", "tool_name": tool_name,
                                  "tool_input": tool_input, "tool_response": resp, "hip": hip})
        if code == 2:
            notes.append(err or out)
            continue
        if code != 0:
            print("[config_hooks] PostToolUse 非阻断错误:", code, err[:300])
            continue
        d = _parse(out)
        if d:
            ctx = d.get("additionalContext") or (d.get("hookSpecificOutput") or {}).get("additionalContext")
            if d.get("decision") == "block" and d.get("reason"):
                ctx = d.get("reason")
            if ctx:
                notes.append(str(ctx))
        elif out:
            notes.append(out)
    return "\n".join(n for n in notes if n) or None


def user_prompt_submit(prompt: str, hip: str = "") -> Tuple[Optional[str], Optional[str]]:
    """返回 (block_reason, additional_context)。"""
    blocked, notes = None, []
    for h in _load().get("UserPromptSubmit", []):
        code, out, err = _run(h, {"hook_event_name": "UserPromptSubmit", "prompt": prompt, "hip": hip})
        if code == 2:
            return (err or out or "被 UserPromptSubmit hook 阻止"), None
        if code != 0:
            continue
        d = _parse(out)
        if d:
            if str(d.get("decision", "")).lower() == "block":
                return str(d.get("reason") or "被 hook 阻止"), None
            ctx = d.get("additionalContext") or (d.get("hookSpecificOutput") or {}).get("additionalContext")
            if ctx:
                notes.append(str(ctx))
        elif out:
            notes.append(out)
    return blocked, ("\n".join(notes) or None)


def stop_check(last_text: str, hip: str = "", stop_hook_active: bool = False) -> Optional[str]:
    """Stop：模型准备结束回合时同步运行。退出码 2 或 {"decision": "block", "reason": ...}
    → 返回原因（模型据此继续）；否则 None。stop_hook_active=True 表示本回合已被 Stop hook
    阻止过——hook 应据此避免无限循环（与 Claude Code 相同的约定）。"""
    for h in _load().get("Stop", []):
        code, out, err = _run(h, {"hook_event_name": "Stop", "last_assistant_message": last_text,
                                  "stop_hook_active": bool(stop_hook_active), "hip": hip})
        if code == 2:
            return err or out or "Stop hook 要求继续"
        if code != 0:
            print("[config_hooks] Stop hook 非阻断错误:", code, err[:300])
            continue
        d = _parse(out)
        if d and str(d.get("decision", "")).lower() == "block":
            return str(d.get("reason") or "Stop hook 要求继续")
    return None


def fire_async(event: str, payload: dict) -> None:
    """Stop / SessionStart：后台触发，不等结果。"""
    hooks = _load().get(event, [])
    if not hooks:
        return

    def _go():
        for h in hooks:
            code, out, err = _run(h, dict(payload, hook_event_name=event))
            if code not in (0,):
                print("[config_hooks] %s hook 退出码 %s: %s" % (event, code, err[:300]))
    threading.Thread(target=_go, daemon=True).start()
