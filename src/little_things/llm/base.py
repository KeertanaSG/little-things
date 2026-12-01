"""Provider-neutral LLM interface. Business logic depends only on this module."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """Server not reachable or model not installed."""


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelResourceUsage:
    memory_bytes: int | None = None
    vram_bytes: int | None = None


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate_json(
        self, system: str, user: str, json_schema: dict[str, Any]
    ) -> LLMResponse:
        """Deterministic, schema-constrained generation. Returns raw JSON text."""

    @abstractmethod
    def health(self) -> tuple[bool, str]:
        """(ok, human-readable detail)."""

    def resource_usage(self) -> ModelResourceUsage:
        return ModelResourceUsage()
