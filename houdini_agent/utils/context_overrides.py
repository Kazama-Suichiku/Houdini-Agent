# -*- coding: utf-8 -*-
"""用户手动指定的上下文上限：<数据目录>/config/context_limits.json。

设置 › 模型与供应商 里的「上下文上限」改的就是这个文件，也可以直接编辑它。

供应商报的是默认窗口，账号实际能用的可能更大（如 ChatGPT 订阅默认 272K，可以开到更大），
由用户按供应商 + 模型改写。文件保存后下一次读取就生效（按修改时间判断），不用重启。
自定义供应商的模型在「管理供应商」里直接填上下文，不走这里。
"""

import json
import os
import re
import threading

from shared.common_utils import get_config_dir

FILE_NAME = "context_limits.json"
PROVIDERS = ("codex", "claude_sub", "antigravity", "openai", "deepseek", "openrouter")
MIN_LIMIT = 8000
MAX_LIMIT = 20000000

_TEMPLATE = {
    "_说明": [
        "在这里手动指定模型的上下文上限（token），保存后发下一条消息就生效，不用重启。",
        "写法：\"模型名\": 1005000，也可以写 \"1005k\" 或 \"1m\"；\"*\" 表示这个供应商的所有模型，单独写的模型优先。",
        "例：\"codex\": {\"gpt-6.3-astra\": \"1005k\"}",
        "codex = ChatGPT 订阅，claude_sub = Claude 订阅，antigravity = Google 反重力。",
        "没写的模型用供应商给的默认值。写得比账号实际能用的大，长对话会被服务端拒绝；上下文越大也越耗额度。",
    ],
    "_help": [
        "Set a model's context limit in tokens. Save the file and the next message uses it; no restart needed.",
        "Write \"model\": 1005000, or \"1005k\" / \"1m\". \"*\" covers every model of that provider; a named model wins over it.",
        "Example: \"codex\": {\"gpt-6.3-astra\": \"1005k\"}",
        "codex = ChatGPT subscription, claude_sub = Claude subscription, antigravity = Google Antigravity.",
        "Models not listed keep the provider's default. If you set more than your account allows, the server rejects "
        "long chats; a larger context also uses more of your quota.",
    ],
    "codex": {},
    "claude_sub": {},
    "antigravity": {},
}

_LOCK = threading.Lock()
_CACHE = {"key": None, "limits": {}, "error": ""}


def file_path() -> str:
    return os.path.join(get_config_dir(), FILE_NAME)


def ensure_file() -> str:
    """文件不存在就写一份带说明的模板；返回路径。"""
    path = file_path()
    if not os.path.isfile(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(_TEMPLATE, f, ensure_ascii=False, indent=2)
    return path


def parse_limit(value):
    """1005000 / "1005k" / "1.05m" → token 数；写得不对返回 None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        n = float(value)
    else:
        m = re.fullmatch(r"\s*([\d_,]+(?:\.\d+)?)\s*([km]?)\s*", str(value), re.I)
        if not m:
            return None
        try:
            n = float(m.group(1).replace(",", "").replace("_", ""))
        except ValueError:
            return None
        n *= {"": 1, "k": 1000, "m": 1000000}[m.group(2).lower()]
    return int(round(n)) if MIN_LIMIT <= n <= MAX_LIMIT else None


def _parse(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("最外层要是 { }")
    limits, bad = {}, []
    for prov, models in data.items():
        if prov.startswith("_"):
            continue
        if prov not in PROVIDERS:
            bad.append("没有供应商「%s」" % prov)
            continue
        if not isinstance(models, dict):
            bad.append("「%s」后面要是 { }" % prov)
            continue
        for model, value in models.items():
            n = parse_limit(value)
            if n is None:
                bad.append("「%s」的值 %s 看不懂" % (model, json.dumps(value, ensure_ascii=False)))
            else:
                limits.setdefault(prov, {})[model.strip()] = n
    return limits, "；".join(bad)


def _load() -> dict:
    path = file_path()
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        key = (path, 0, 0)
    with _LOCK:
        if _CACHE["key"] == key:
            return _CACHE
        limits, error = {}, ""
        if key[1]:
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    limits, error = _parse(f.read())
            except (OSError, ValueError) as e:
                error = "不是正确的 JSON（%s）" % e
        _CACHE.update(key=key, limits=limits, error=error)
        return _CACHE


def get(provider, model):
    """用户给这个模型指定的上下文上限；没指定返回 None。"""
    models = _load()["limits"].get(str(provider or ""), {})
    return models.get(str(model or "")) or models.get("*")


def overrides() -> dict:
    """文件里所有生效的条目：{供应商: {模型或 "*": token 数}}。"""
    return {p: dict(m) for p, m in _load()["limits"].items()}


def set_limit(provider, model, value):
    """改一个模型的上限并写回文件；value 为空表示恢复默认。返回生效的 token 数（恢复默认为 None）。
    写得不对抛 ValueError（说明怎么写）；文件本身坏了也抛 ValueError，不覆盖用户的文件。"""
    provider, model = str(provider or ""), str(model or "").strip()
    if provider not in PROVIDERS or not model:
        raise ValueError("没有这个供应商或模型")
    n = None
    if str(value if value is not None else "").strip():
        n = parse_limit(value)
        if n is None:
            raise ValueError("填 8k 到 20m 之间的数，比如 1005k、1m 或 1005000")
    path = ensure_file()
    with _LOCK:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.loads(f.read())
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("配置文件格式有误，先打开修好或删掉它（%s）" % path)
        models = data.get(provider)
        if not isinstance(models, dict):
            models = data[provider] = {}
        if n is None:
            models.pop(model, None)
        else:
            models[model] = n
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    return n


def error() -> str:
    """文件里写错的地方（没错为空）；写错的条目不生效。"""
    return _load()["error"]
