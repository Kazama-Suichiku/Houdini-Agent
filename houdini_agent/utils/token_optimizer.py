# -*- coding: utf-8 -*-
"""模型定价与费用计算（USD / 1M tokens）：calculate_cost() 按命中缓存 / 写缓存 / 未命中分别计价。"""

from typing import Dict

# ============================================================
# 每模型定价（USD / 1M tokens）—— 对齐 Cursor
# ============================================================

# 格式: {model_pattern: {input, input_cache, output, reasoning(可选)}}
# input_cache: 缓存命中时的输入价格
# reasoning: 推理 token 的输出价格（若无则用 output）
MODEL_PRICING: Dict[str, Dict[str, float]] = {
    # ---- DeepSeek（官方标准时段价） ----
    'deepseek-v4-flash-vision-exp': {'input': 0.44, 'input_cache': 0.014, 'output': 1.32, 'reasoning': 1.32},
    'deepseek-v4.1-flash':  {'input': 0.30,  'input_cache': 0.006, 'output': 1.20, 'reasoning': 1.20},
    'deepseek-v4-flash':    {'input': 0.44,  'input_cache': 0.014, 'output': 1.32, 'reasoning': 1.32},
    'deepseek-v4-pro':      {'input': 1.32,  'input_cache': 0.044, 'output': 3.96, 'reasoning': 3.96},
    'deepseek-chat':        {'input': 0.27,  'input_cache': 0.07,  'output': 1.10},
    'deepseek-reasoner':    {'input': 0.55,  'input_cache': 0.14,  'output': 2.19, 'reasoning': 2.19},
    # ---- OpenAI ----
    'gpt-6.2-sol':          {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    'gpt-6.2-astra':        {'input': 10.00, 'input_cache': 1.00,  'output': 50.00, 'reasoning': 50.00},
    'gpt-6-astra':          {'input': 10.00, 'input_cache': 1.00,  'output': 50.00, 'reasoning': 50.00},
    'gpt-6.1-sol':          {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    'gpt-6.1-terra':        {'input': 2.00,  'input_cache': 0.20,  'output': 12.00, 'reasoning': 12.00},
    'gpt-6-sol':            {'input': 2.00,  'input_cache': 0.20,  'output': 10.00, 'reasoning': 10.00},
    'gpt-6-luna':           {'input': 0.10,  'input_cache': 0.01,  'output': 0.50,  'reasoning': 0.50},
    'gpt-5.6-sol-pro':      {'input': 2.00,  'input_cache': 0.20,  'output': 10.00, 'reasoning': 10.00},
    'gpt-5.6-sol':          {'input': 4.00,  'input_cache': 0.40,  'output': 20.00, 'reasoning': 20.00},
    'gpt-5.6-terra':        {'input': 2.00,  'input_cache': 0.20,  'output': 12.00, 'reasoning': 12.00},
    'gpt-5.6-luna':         {'input': 0.20,  'input_cache': 0.02,  'output': 1.20,  'reasoning': 1.20},
    'gpt-5.5':              {'input': 5.00,  'input_cache': 0.50,  'output': 30.00, 'reasoning': 30.00},
    'gpt-5.4':              {'input': 2.50,  'input_cache': 0.25,  'output': 15.00, 'reasoning': 15.00},
    'gpt-5.2':              {'input': 2.50,  'input_cache': 1.25,  'output': 10.00},
    'gpt-5.3-codex':        {'input': 3.00,  'input_cache': 1.50,  'output': 12.00},
    'o3':                   {'input': 10.00, 'input_cache': 2.50,  'output': 40.00, 'reasoning': 40.00},
    'o3-mini':              {'input': 1.10,  'input_cache': 0.55,  'output': 4.40,  'reasoning': 4.40},
    'o4-mini':              {'input': 1.10,  'input_cache': 0.275, 'output': 4.40,  'reasoning': 4.40},
    # ---- Claude (Duojie / OpenRouter / 订阅；OpenRouter 的 4.8 写法为 claude-opus-4.8) ----
    'claude-fable-5-2':     {'input': 8.00,  'input_cache': 0.80,  'input_cache_write': 10.00, 'output': 40.00, 'reasoning': 40.00},
    'claude-fable-5-1':     {'input': 10.00, 'input_cache': 1.00,  'input_cache_write': 12.50, 'output': 50.00, 'reasoning': 50.00},
    'claude-fable-5.1':     {'input': 10.00, 'input_cache': 1.00,  'input_cache_write': 12.50, 'output': 50.00, 'reasoning': 50.00},
    'claude-fable-5':       {'input': 10.00, 'input_cache': 1.00,  'input_cache_write': 12.50, 'output': 50.00, 'reasoning': 50.00},
    'claude-opus-5-5':      {'input': 4.00,  'input_cache': 0.20,  'input_cache_write': 5.00,  'output': 20.00, 'reasoning': 20.00},
    'claude-sonnet-5-5':    {'input': 2.00,  'input_cache': 0.10,  'input_cache_write': 2.50,  'output': 10.00, 'reasoning': 10.00},
    'claude-haiku-5-5':     {'input': 0.10,  'input_cache': 0.01,  'input_cache_write': 0.125, 'output': 0.50},
    'claude-opus-5':        {'input': 5.00,  'input_cache': 0.50,  'input_cache_write': 6.25,  'output': 25.00, 'reasoning': 25.00},
    'claude-sonnet-5':      {'input': 2.00,  'input_cache': 0.20,  'input_cache_write': 2.50,  'output': 10.00, 'reasoning': 10.00},
    'claude-opus-4-8':      {'input': 5.00,  'input_cache': 0.50,  'input_cache_write': 6.25,  'output': 25.00, 'reasoning': 25.00},
    'claude-opus-4.8':      {'input': 5.00,  'input_cache': 0.50,  'input_cache_write': 6.25,  'output': 25.00, 'reasoning': 25.00},
    'claude-opus-4-7':      {'input': 5.00,  'input_cache': 0.50,  'input_cache_write': 6.25,  'output': 25.00, 'reasoning': 25.00},
    'claude-opus-4-6':      {'input': 5.00,  'input_cache': 0.50,  'input_cache_write': 6.25,  'output': 25.00, 'reasoning': 25.00},
    'kiro-auto':            {'input': 2.00,  'input_cache': 0.20,  'input_cache_write': 2.50,  'output': 10.00, 'reasoning': 10.00},
    'claude-opus-4-5':      {'input': 15.00, 'input_cache': 1.50,  'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-5-kiro': {'input': 15.00, 'input_cache': 1.50,  'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-5-max':  {'input': 15.00, 'input_cache': 1.50,  'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-6-normal': {'input': 15.00, 'input_cache': 1.50, 'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-6-kiro': {'input': 15.00, 'input_cache': 1.50,  'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-6-gemini': {'input': 15.00, 'input_cache': 1.50, 'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-opus-4-6-max': {'input': 15.00, 'input_cache': 1.50, 'input_cache_write': 18.75, 'output': 75.00, 'reasoning': 75.00},
    'claude-sonnet-4-5':    {'input': 3.00,  'input_cache': 0.30,  'input_cache_write': 3.75,  'output': 15.00, 'reasoning': 15.00},
    'claude-sonnet-4-6':    {'input': 3.00,  'input_cache': 0.30,  'input_cache_write': 3.75,  'output': 15.00, 'reasoning': 15.00},
    'claude-haiku-4-5':     {'input': 0.80,  'input_cache': 0.08,  'input_cache_write': 1.00,  'output': 4.00},
    # ---- Gemini ----
    'gemini-3-pro-image-preview': {'input': 1.25, 'input_cache': 0.30, 'output': 10.00},
    'gemini-3-flash':       {'input': 0.50,  'input_cache': 0.125, 'output': 3.00},
    'gemini-3.1-flash-lite': {'input': 0.15, 'input_cache': 0.04,  'output': 0.60},
    'gemini-3.5-flash-lite': {'input': 0.15, 'input_cache': 0.04,  'output': 0.60},
    'gemini-3.1-pro':       {'input': 2.00,  'input_cache': 0.20,  'output': 12.00},
    'gemini-3.8-flash':     {'input': 0.75,  'input_cache': 0.075, 'output': 3.75},
    'gemini-4-argon':       {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    'gemini-4-carbon':      {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    'gemini-4-hydrogen':    {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    'gemini-4-neon':        {'input': 2.00,  'input_cache': 0.10,  'output': 10.00, 'reasoning': 10.00},
    # ---- GLM (智谱清言) ----
    'glm-4.7':              {'input': 0.50,  'input_cache': 0.50,  'output': 0.50},
    'glm-5-turbo':          {'input': 1.20,  'input_cache': 0.24,  'output': 4.00},
    'glm-5.1':              {'input': 0.97,  'input_cache': 0.18,  'output': 3.04},
    'glm-5.2':              {'input': 0.97,  'input_cache': 0.19,  'output': 3.04},
    'glm-5.3-flashx':       {'input': 0.07,  'input_cache': 0.015, 'output': 0.25},
    'glm-5.3-flash':        {'input': 0.07,  'input_cache': 0.015, 'output': 0.25},
    'glm-5.3':              {'input': 1.40,  'input_cache': 0.14,  'output': 4.40},
    # ---- Grok ----
    'grok-4.7':             {'input': 2.00,  'input_cache': 0.50,  'output': 6.00, 'reasoning': 6.00},
    'grok-4.6':             {'input': 2.00,  'input_cache': 0.50,  'output': 6.00, 'reasoning': 6.00},
    'grok-4.5':             {'input': 2.00,  'input_cache': 0.30,  'output': 6.00, 'reasoning': 6.00},
    # ---- Kimi ----
    'kimi-k3':              {'input': 0.50,  'input_cache': 0.30,  'output': 12.00},
    'kimi-k2.5':            {'input': 2.00,  'input_cache': 0.50,  'output': 8.00},
    # ---- MiniMax ----
    'minimax-m3':           {'input': 0.30,  'input_cache': 0.06,  'output': 1.20},
    'MiniMax-M2.5':         {'input': 1.00,  'input_cache': 0.25,  'output': 4.00},
    'MiniMax-M2.7':         {'input': 1.00,  'input_cache': 0.25,  'output': 4.00},
    'MiniMax-M2.7-highspeed': {'input': 1.00, 'input_cache': 0.25, 'output': 4.00},
    # ---- Qwen ----
    'qwen3.5-plus':         {'input': 0.80,  'input_cache': 0.20,  'output': 2.00},
    'qwen-plus':            {'input': 0.80,  'input_cache': 0.20,  'output': 2.00},
    'qwen-max':             {'input': 2.00,  'input_cache': 0.50,  'output': 6.00},
    'qwen-turbo':           {'input': 0.30,  'input_cache': 0.05,  'output': 0.60},
}

# 默认定价（无法匹配时使用，按 DeepSeek-chat 计价）
_DEFAULT_PRICING = {'input': 0.27, 'input_cache': 0.07, 'output': 1.10}


def _match_pricing(model: str) -> Dict[str, float]:
    """模型名 → 定价字典（支持模糊匹配）"""
    if not model:
        return _DEFAULT_PRICING
    m = model.lower().strip()
    # OpenRouter 形式 "vendor/model" → 去掉厂商前缀再匹配
    if '/' in m:
        m = m.rsplit('/', 1)[-1]
    # 精确匹配（表中 key 大小写不一，统一小写比较）
    lowered = {k.lower(): v for k, v in MODEL_PRICING.items()}
    if m in lowered:
        return lowered[m]
    # 版本号写法归一后的精确匹配（OpenRouter claude-opus-5.5 ↔ claude-opus-5-5）。
    # 必须先于前缀匹配，否则 claude-opus-5.5 会被前缀 claude-opus-5 抢走
    normalized = {k.replace('.', '-'): v for k, v in lowered.items()}
    mn = m.replace('.', '-')
    if mn in normalized:
        return normalized[mn]
    # 前缀匹配（如 claude-sonnet-4-5-xxx → claude-sonnet-4-5）
    for key in sorted(lowered.keys(), key=len, reverse=True):
        if m.startswith(key):
            return lowered[key]
    for key in sorted(normalized.keys(), key=len, reverse=True):
        if mn.startswith(key):
            return normalized[key]
    return _DEFAULT_PRICING


def calculate_cost(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_hit: int = 0,
    cache_miss: int = 0,
    reasoning_tokens: int = 0,
    cache_write: int = 0,
) -> float:
    """计算单次 API 调用费用（USD）

    Args:
        model: 模型名
        input_tokens: 总输入 token（prompt_tokens，包含缓存命中与缓存写入）
        output_tokens: 总输出 token（completion_tokens，含 reasoning）
        cache_hit: 缓存命中读取 token（按 input_cache 计价）
        cache_miss: 普通未命中输入 token（按 input 计价；缺省时由 input_tokens - cache_hit - cache_write 推算）
        reasoning_tokens: 推理 token（是 output_tokens 的子集）
        cache_write: 缓存写入 token（如 Anthropic cache_creation_input_tokens，按 input_cache_write 或 1.25× input 计价）
    """
    p = _match_pricing(model)
    M = 1_000_000.0

    inp = max(0, int(input_tokens or 0))
    chit = max(0, int(cache_hit or 0))
    cwrite = max(0, int(cache_write or 0))
    cmiss = max(0, int(cache_miss or 0))

    # 输入费用：确保 OpenAI / CPA 仅返回 cached_tokens（cache_miss=0）时，
    # 仍按正常输入价对 (input_tokens - cache_hit - cache_write) 计费，绝不漏算！
    if inp > 0:
        chit = min(chit, inp)
        cwrite = min(cwrite, max(0, inp - chit))
        uncached = max(0, inp - chit - cwrite)
    else:
        uncached = cmiss

    cache_read_price = p.get('input_cache', p['input'])
    cache_write_price = p.get('input_cache_write', p['input'] * 1.25)
    in_cost = (chit * cache_read_price + cwrite * cache_write_price + uncached * p['input']) / M

    # 输出费用
    reasoning_price = p.get('reasoning', p['output'])
    normal_out = max(0, int(output_tokens or 0) - int(reasoning_tokens or 0))
    out_cost = (normal_out * p['output'] + max(0, int(reasoning_tokens or 0)) * reasoning_price) / M

    return in_cost + out_cost
