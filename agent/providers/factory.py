from __future__ import annotations

import os

from agent.config import Config
from agent.providers.base import Provider


class ProviderConfigError(RuntimeError):
    pass


def get_provider(config: Config) -> Provider:
    if config.provider == "anthropic":
        from agent.providers.anthropic_provider import AnthropicProvider

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ProviderConfigError("缺少 ANTHROPIC_API_KEY 环境变量，请在 .env 或环境变量中设置")
        return AnthropicProvider(api_key=api_key, model=config.model)

    if config.provider == "openai":
        from agent.providers.openai_provider import OpenAIProvider

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise ProviderConfigError("缺少 OPENAI_API_KEY 环境变量，请在 .env 或环境变量中设置")
        return OpenAIProvider(api_key=api_key, model=config.model, base_url=config.base_url)

    raise ProviderConfigError(f"未知 provider: {config.provider!r}，可选值为 anthropic|openai")
