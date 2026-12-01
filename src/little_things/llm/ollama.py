"""Ollama implementation of LLMProvider (https://github.com/ollama/ollama/blob/main/docs/api.md)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from ..config import Settings
from .base import LLMError, LLMProvider, LLMResponse, LLMUnavailable, ModelResourceUsage


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.s = settings
        self.client = client or httpx.Client(
            base_url=settings.ollama_endpoint, timeout=settings.llm_timeout_s
        )

    def generate_json(self, system: str, user: str, json_schema: dict[str, Any]) -> LLMResponse:
        payload = {
            "model": self.s.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": json_schema,  # grammar-constrained decoding
            "stream": False,
            "keep_alive": self.s.llm_keep_alive,
            "options": {
                "temperature": self.s.llm_temperature,
                "seed": self.s.llm_seed,
                "top_k": 1,
                "num_ctx": self.s.llm_context_length,
                "num_predict": self.s.llm_max_output_tokens,
            },
        }
        t0 = time.perf_counter()
        try:
            r = self.client.post("/api/chat", json=payload)
        except httpx.TransportError as e:
            raise LLMUnavailable(f"Ollama not reachable at {self.s.ollama_endpoint}: {e}") from e
        if r.status_code == 404:
            raise LLMUnavailable(
                f"Model {self.s.llm_model!r} not found. Run: ollama pull {self.s.llm_model}"
            )
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            model=data.get("model", self.s.llm_model),
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
            latency_s=time.perf_counter() - t0,
            raw={k: v for k, v in data.items() if k != "message"},
        )

    def health(self) -> tuple[bool, str]:
        try:
            r = self.client.get("/api/tags", timeout=5)
            r.raise_for_status()
        except httpx.HTTPError as e:
            return False, f"Ollama not reachable at {self.s.ollama_endpoint} ({e})"
        names = {m["name"] for m in r.json().get("models", [])}
        wanted = self.s.llm_model
        if wanted in names or f"{wanted}:latest" in names:
            return True, f"Ollama OK, model {wanted} installed"
        return False, f"Model {wanted} not installed (have: {sorted(names)}). ollama pull {wanted}"

    def resource_usage(self) -> ModelResourceUsage:
        try:
            r = self.client.get("/api/ps", timeout=5)
            r.raise_for_status()
        except httpx.HTTPError:
            return ModelResourceUsage()
        for m in r.json().get("models", []):
            if m.get("name") == self.s.llm_model or m.get("model") == self.s.llm_model:
                return ModelResourceUsage(memory_bytes=m.get("size"), vram_bytes=m.get("size_vram"))
        return ModelResourceUsage()
