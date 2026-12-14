import os
from typing import Optional
from raglemetry.generation.provider import LLMProvider
from raglemetry.generation.openrouter import OpenRouterProvider
from raglemetry.generation.ollama import OllamaProvider
from raglemetry.config import get_llm_provider, OPENROUTER_API_KEY


def get_provider() -> Optional[LLMProvider]:
    provider_name = get_llm_provider()
    
    if provider_name == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY", OPENROUTER_API_KEY)
        try:
            return OpenRouterProvider(api_key=api_key)
        except Exception:
            return None
    
    elif provider_name == "ollama":
        try:
            provider = OllamaProvider()
            if provider.health_check():
                return provider
            return None
        except Exception:
            return None
    
    return None


__all__ = ["LLMProvider", "OpenRouterProvider", "OllamaProvider", "get_provider"]