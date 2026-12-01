from ..config import Settings
from .base import LLMError, LLMProvider, LLMResponse, LLMUnavailable


def get_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "ollama":
        from .ollama import OllamaProvider

        return OllamaProvider(settings)
    # Extension point: "llamacpp" (llama-server, OpenAI-compatible), "mlx" (mlx_lm.server),
    # or a hosted provider. Paid providers must remain opt-in (LT_PAID_FALLBACK_ENABLED).
    raise ValueError(f"Unknown LLM provider {settings.llm_provider!r}")


__all__ = ["LLMError", "LLMProvider", "LLMResponse", "LLMUnavailable", "get_provider"]
