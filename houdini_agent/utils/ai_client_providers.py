# -*- coding: utf-8 -*-
import os
import re
from typing import Optional

from shared.common_utils import load_config, save_config


class AIClientProvidersMixin:
    """API provider management: keys, URLs, model selection, usage parsing."""

    OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
    DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
    OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"  # OpenRouter（OpenAI 兼容）

    # ChatGPT 订阅（codex）推理设置：由 UI 在每轮开始前写入（set_reasoning）
    _REASONING_EFFORT: str = ''

    # Custom provider 运行时配置
    _CUSTOM_API_URL: str = ''
    _CUSTOM_SUPPORTS_FC: bool = True
    _CUSTOM_ANTHROPIC_PROTOCOL: bool = False

    _usage_keys_logged = False  # 类变量：只打印一次原始 usage 完整结构

    def _read_api_key(self, provider: str) -> Optional[str]:
        provider = (provider or 'openai').lower()

        env_map = {
            'openai': ['OPENAI_API_KEY', 'DCC_AI_OPENAI_API_KEY'],
            'deepseek': ['DEEPSEEK_API_KEY', 'DCC_AI_DEEPSEEK_API_KEY'],
            'openrouter': ['OPENROUTER_API_KEY', 'DCC_AI_OPENROUTER_API_KEY'],
            'custom': ['CUSTOM_API_KEY', 'DCC_AI_CUSTOM_API_KEY'],
        }
        for env_var in env_map.get(provider, []):
            key = os.environ.get(env_var)
            if key:
                return key
        cfg, _ = load_config('ai', dcc_type='houdini')
        if cfg:
            key_map = {
                'openai': 'openai_api_key', 'deepseek': 'deepseek_api_key',
                'openrouter': 'openrouter_api_key',
                'custom': 'custom_api_key',
            }
            return cfg.get(key_map.get(provider, '')) or None
        return None

    def has_api_key(self, provider: str = 'openai') -> bool:
        provider = (provider or 'openai').lower()
        # Custom: 只要配置了 URL 就算可用（Key 可选）
        if provider == 'custom':
            return bool(self._CUSTOM_API_URL)
        # 订阅（ChatGPT / Claude）：以本机 CPA 是否登录了对应账号为准
        kind = self._sub_kind(provider)
        if kind:
            try:
                from houdini_agent.subscription import manager
                return manager.logged_in(kind)
            except Exception:
                return False
        return bool(self._api_keys.get(provider))

    @staticmethod
    def _sub_kind(provider):
        """订阅供应商（codex / claude_sub / antigravity）→ CPA 凭据类型；其它返回 None。"""
        return {'codex': 'codex', 'claude_sub': 'claude', 'antigravity': 'antigravity'}.get((provider or '').lower())

    def _get_api_key(self, provider: str) -> Optional[str]:
        provider = (provider or 'openai').lower()
        if self._sub_kind(provider):
            # 本机 CPA 的客户端 key（不是 OpenAI / Anthropic 凭据；订阅凭据只留在 CPA 的 auth 目录）
            from houdini_agent.subscription import manager
            return manager.client_key()
        return self._api_keys.get(provider)

    def set_api_key(self, key: str, persist: bool = False, provider: str = 'openai') -> bool:
        provider = (provider or 'openai').lower()
        key = (key or '').strip()
        if not key:
            return False
        self._api_keys[provider] = key
        if persist:
            cfg, _ = load_config('ai', dcc_type='houdini')
            cfg = cfg or {}
            key_map = {'openai': 'openai_api_key', 'deepseek': 'deepseek_api_key',
                       'openrouter': 'openrouter_api_key', 'custom': 'custom_api_key'}
            cfg[key_map.get(provider, f'{provider}_api_key')] = key
            ok, _ = save_config('ai', cfg, dcc_type='houdini')
            return ok
        return True

    def _is_anthropic_protocol(self, provider: str, model: str) -> bool:
        """判断是否应使用 Anthropic Messages 协议（而非 OpenAI 协议）。
        Claude 订阅经本机 CPA 的原生 /v1/messages：缓存断点和缓存时长由我们控制（OpenAI 兼容接口做不到）。"""
        provider = (provider or '').lower()
        return provider == 'claude_sub' or (provider == 'custom' and bool(self._CUSTOM_ANTHROPIC_PROTOCOL))

    def _long_cache_ttl(self, provider: str) -> bool:
        """提示缓存用 1 小时（默认 5 分钟）：Claude 订阅，或直连 api.anthropic.com 的自定义端点。
        长任务（渲染、Meshy、用户隔几分钟才回复）中间停顿超过 5 分钟时，不用整段上下文全价重算。
        其它 Anthropic 兼容端点不一定认 ttl 字段，保持默认。"""
        provider = (provider or '').lower()
        if provider == 'claude_sub':
            return True
        if provider == 'custom':
            from urllib.parse import urlparse
            host = (urlparse(str(self._CUSTOM_API_URL or '')).hostname or '').lower()
            return host == 'anthropic.com' or host.endswith('.anthropic.com')
        return False

    @staticmethod
    def _build_image_block(img_b64: str, img_mt: str, use_anthropic: bool) -> dict:
        """根据协议返回正确格式的图片内容块。"""
        if use_anthropic:
            # Anthropic Messages: {"type":"image","source":{"type":"base64",...}}
            return {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img_mt,
                    "data": img_b64,
                }
            }
        # OpenAI Vision: {"type":"image_url","image_url":{"url":"data:..."}}
        return {"type": "image_url", "image_url": {"url": f"data:{img_mt};base64,{img_b64}"}}

    def _normalize_chat_url(self, url: str) -> str:
        """将基础 URL 规范化为 chat completions 端点

        支持的输入格式：
          - https://integrate.api.nvidia.com/v1          -> 追加 /chat/completions
          - https://example.com/v1/chat/completions      -> 保持不变
          - https://example.com/v1/responses             -> 保持不变（走 Responses 接口）
          - http://localhost:1234/v1                      -> 追加 /chat/completions
        """
        url = url.rstrip('/')
        if url.endswith(('/chat/completions', '/responses')):
            return url
        if url.endswith('/v1'):
            return url + '/chat/completions'
        return url

    # 运行中得知的：(端点, 模型) 要求改用 Responses；端点不给推理摘要（OpenAI 组织未验证）
    _RESPONSES_REQUIRED: set = set()
    _NO_REASONING_SUMMARY: set = set()

    def _uses_responses(self, provider: str, url: str, model: str) -> bool:
        """这次请求是否走 OpenAI Responses 接口（见 openai_responses）。
        OpenAI 官方端点一律走；中转默认走 Chat Completions，端点明说要用 Responses 时改走。"""
        if (provider or '').lower() not in ('openai', 'custom'):
            return False
        from urllib.parse import urlparse
        return (url.endswith('/responses') or (urlparse(url).hostname or '').lower() == 'api.openai.com'
                or (url, model) in self._RESPONSES_REQUIRED)

    def _needs_responses(self, url: str, model: str, status: int, error: str) -> bool:
        """Chat Completions 报错说这个模型得用 /v1/responses：记住，之后都改走。"""
        if status not in (400, 404) or 'v1/responses' not in str(error) or not url.endswith('/chat/completions'):
            return False
        print(f"[AI Client] {model} 需要 Responses 接口，改用 /responses")
        self._RESPONSES_REQUIRED.add((url, model))
        return True

    def _responses_request(self, url: str, payload: dict, thinking: bool) -> tuple:
        """Chat Completions 的 (端点, 请求体) → Responses 的。"""
        from houdini_agent.utils import openai_responses
        url = url[:-len('/chat/completions')] + '/responses' if url.endswith('/chat/completions') else url
        return url, openai_responses.to_payload(payload, thinking and url not in self._NO_REASONING_SUMMARY)

    def _get_api_url(self, provider: str, model: str = '') -> str:
        provider = (provider or 'openai').lower()
        if provider == 'deepseek':
            return self.DEEPSEEK_API_URL
        elif provider == 'openrouter':
            return self.OPENROUTER_API_URL
        elif self._sub_kind(provider):
            # 本机 CPA（ChatGPT / Claude 订阅）：没在跑就拉起；未登录时抛出明确错误
            from houdini_agent.subscription import manager
            if not manager.logged_in(self._sub_kind(provider)):
                raise RuntimeError("%s尚未登录，请在模型菜单里点「登录」" % self._get_vendor_name(provider))
            manager.ensure_running()
            return manager.messages_url() if provider == 'claude_sub' else manager.chat_url()
        elif provider == 'custom':
            raw = self._CUSTOM_API_URL or self.OPENAI_API_URL
            return self._normalize_chat_url(raw)
        return self.OPENAI_API_URL

    def _get_vendor_name(self, provider: str) -> str:
        names = {
            'openai': 'OpenAI', 'deepseek': 'DeepSeek',
            'openrouter': 'OpenRouter',
            'codex': 'ChatGPT 订阅', 'claude_sub': 'Claude 订阅', 'antigravity': 'Google 反重力',
            'custom': 'Custom',
        }
        return names.get(provider, provider)

    def set_reasoning(self, effort: str = ''):
        """本轮的推理强度。空 = 用该模型的默认强度（OpenAI 直连 / 自定义中转则不发送这个参数）。"""
        self._REASONING_EFFORT = (effort or '').strip().lower()

    _CLAUDE_ID = re.compile(r"claude-(fable|mythos|opus|sonnet|haiku)-(\d+)(?:[-.](\d{1,2})(?!\d))?(?!\d)", re.I)

    @classmethod
    def claude_effort_levels(cls, model: str) -> list:
        """Claude API 的 output_config.effort 可选级别（按模型）；不支持 effort 的旧模型返回空。"""
        m = cls._CLAUDE_ID.search(str(model or ""))
        if not m:
            return []
        tier, major, minor = m.group(1).lower(), int(m.group(2)), int(m.group(3) or 0)
        allv = ["low", "medium", "high", "xhigh", "max"]
        if major >= 5:
            return allv if (tier != "haiku" or (major, minor) >= (5, 5)) else []
        if tier == "opus" and minor >= 7:
            return allv
        if tier in ("opus", "sonnet") and minor == 6:
            return ["low", "medium", "high", "max"]
        if tier == "opus" and minor == 5:
            return ["low", "medium", "high"]
        return []

    @classmethod
    def claude_default_effort(cls, model: str) -> str:
        """Claude API 不传 effort 时的级别：Opus 5.5 / Haiku 5.5 是 medium，其余 high。"""
        m = cls._CLAUDE_ID.search(str(model or ""))
        if m and m.group(1).lower() in ("opus", "haiku") and (int(m.group(2)), int(m.group(3) or 0)) == (5, 5):
            return "medium"
        return "high"

    def set_custom_provider(self, api_url: str, api_key: str = '', supports_fc: bool = True,
                            anthropic_protocol: bool = False):
        """设置 Custom Provider 的运行时配置

        Args:
            api_url: API 端点 URL（OpenAI 兼容或 Anthropic Messages）
            api_key: API Key（可为空）
            supports_fc: 是否支持原生 Function Calling
            anthropic_protocol: True 则使用 Anthropic Messages 格式，False 使用 OpenAI Chat Completions 格式
        """
        self._CUSTOM_API_URL = api_url.strip()
        self._CUSTOM_SUPPORTS_FC = supports_fc
        self._CUSTOM_ANTHROPIC_PROTOCOL = bool(anthropic_protocol)
        if api_key:
            self._api_keys['custom'] = api_key.strip()

    @staticmethod
    def is_reasoning_model(model: str) -> bool:
        """判断模型是否为原生推理模型（API 返回 reasoning_content 字段）

        仅限明确通过 reasoning_content 字段返回推理的模型：
        DeepSeek V4 (flash/pro), DeepSeek-R1/Reasoner
        注：其它中转模型的思考模式通过系统提示词 <think> 标签实现，不依赖 API 参数
        """
        m = model.lower()
        return (
            'deepseek-v4' in m
            or 'reasoner' in m or 'r1' in m
        )

    @staticmethod
    def _parse_usage(usage: dict) -> dict:
        """解析 API 返回的 usage 数据为统一格式（含 reasoning tokens 和缓存指标）

        缓存字段兼容多种 API 返回格式：
        - OpenAI / CPA / Codex: prompt_tokens（含缓存） + prompt_tokens_details.cached_tokens
        - DeepSeek: prompt_tokens（含缓存） + prompt_cache_hit_tokens + prompt_cache_miss_tokens
        - Anthropic 原生: input_tokens（仅未命中且未写入部分！）+ cache_read_input_tokens + cache_creation_input_tokens
        - Factory 等中转代理: claude_cache_creation_*_tokens, input_tokens_details 内嵌
        """
        if not usage or not isinstance(usage, dict):
            return {}

        # 诊断：首次收到 usage 时打印完整结构（含嵌套 details）
        if not AIClientProvidersMixin._usage_keys_logged:
            AIClientProvidersMixin._usage_keys_logged = True
            print(f"[AI Client] Raw usage keys (首次): {sorted(usage.keys())}")
            for k in ('input_tokens_details', 'prompt_tokens_details',
                      'completion_tokens_details', 'output_tokens_details'):
                v = usage.get(k)
                if v:
                    print(f"[AI Client]   {k}: {v}")

        has_prompt_tokens = 'prompt_tokens' in usage and usage.get('prompt_tokens') is not None
        raw_prompt = int(usage.get('prompt_tokens') or 0)
        raw_input = int(usage.get('input_tokens') or 0)
        is_anthropic_style = (not has_prompt_tokens) and ('input_tokens' in usage)

        # ── 缓存读取（hit）：从多级来源查找 ──
        input_details = usage.get('input_tokens_details') or usage.get('prompt_tokens_details') or {}
        if isinstance(input_details, dict):
            cache_hit = int(
                input_details.get('cached_tokens')
                or input_details.get('cache_read_input_tokens')
                or input_details.get('cache_read_tokens')
                or 0
            )
            cache_write_from_details = int(
                input_details.get('cache_creation_input_tokens')
                or input_details.get('cache_write_tokens')
                or input_details.get('cache_creation_tokens')
                or 0
            )
        else:
            cache_hit = 0
            cache_write_from_details = 0

        if not cache_hit:
            cache_hit = int(
                usage.get('prompt_cache_hit_tokens')
                or usage.get('cache_read_input_tokens')
                or usage.get('cache_read_tokens')
                or usage.get('cache_hit_tokens')
                or 0
            )

        # ── 缓存写入（仅真正的 cache creation，绝不与未命中 miss 混淆） ──
        cache_write_1h = int(usage.get('claude_cache_creation_1_h_tokens') or 0)
        cache_write_5m = int(usage.get('claude_cache_creation_5_m_tokens') or 0)
        factory_cache_write = cache_write_1h + cache_write_5m
        cache_write = int(
            cache_write_from_details
            or usage.get('cache_creation_input_tokens')
            or usage.get('cache_write_tokens')
            or factory_cache_write
            or 0
        )

        # ── 总输入 prompt_tokens 与未命中 cache_miss_tokens ──
        # Anthropic 原生协议中 input_tokens 不含 cache_read 与 cache_creation，需加回得到真实总输入；
        # OpenAI / DeepSeek / CPA 的 prompt_tokens 已包含 cached_tokens。
        if is_anthropic_style:
            prompt_tokens = raw_input + cache_hit + cache_write
            cache_miss = raw_input
        else:
            prompt_tokens = raw_prompt or raw_input
            # 某些中转把 Anthropic 格式字段改名成 prompt_tokens 但仍未把 cache_read/write 计入：
            # 仅当显式存在 Anthropic 缓存字段且 prompt_tokens 小于缓存之和时补齐
            has_anth_cache = any(
                usage.get(k) for k in ('cache_read_input_tokens', 'cache_creation_input_tokens',
                                       'claude_cache_creation_1_h_tokens', 'claude_cache_creation_5_m_tokens')
            )
            if has_anth_cache and prompt_tokens < (cache_hit + cache_write):
                cache_miss = prompt_tokens
                prompt_tokens = prompt_tokens + cache_hit + cache_write
            else:
                if prompt_tokens > 0 and cache_hit > prompt_tokens:
                    cache_hit = prompt_tokens
                explicit_miss = int(usage.get('prompt_cache_miss_tokens') or usage.get('cache_miss_tokens') or 0)
                if explicit_miss > 0:
                    cache_miss = explicit_miss
                else:
                    cache_miss = max(0, prompt_tokens - cache_hit - cache_write)

        completion = int(usage.get('completion_tokens') or usage.get('output_tokens') or 0)
        raw_total = int(usage.get('total_tokens') or 0)
        total = max(raw_total, prompt_tokens + completion)

        # ── 提取 reasoning / thinking tokens ──
        reasoning_tokens = 0
        for det_key in ('completion_tokens_details', 'output_tokens_details'):
            det = usage.get(det_key)
            if isinstance(det, dict):
                reasoning_tokens = int(
                    det.get('reasoning_tokens')
                    or det.get('thinking_tokens')
                    or det.get('thinking')
                    or 0
                )
                if reasoning_tokens:
                    break
        if not reasoning_tokens:
            reasoning_tokens = int(usage.get('reasoning_tokens') or 0)

        return {
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion,
            'reasoning_tokens': reasoning_tokens,
            'total_tokens': total,
            'cache_hit_tokens': cache_hit,
            'cache_write_tokens': cache_write,
            'cache_miss_tokens': cache_miss,
            'cache_hit_rate': (min(cache_hit, prompt_tokens) / prompt_tokens) if prompt_tokens > 0 else 0.0,
        }
