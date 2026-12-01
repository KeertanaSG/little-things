"""Test helpers. The scripted LLM lives here (not in src/) so no production code path can use it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from little_things.config import Settings
from little_things.llm.base import LLMProvider, LLMResponse, LLMUnavailable


class ScriptedLLM(LLMProvider):
    name = "scripted-test-double"

    def __init__(self, outputs: list[dict | str] | None = None, unavailable: bool = False):
        self.outputs = list(outputs or [])
        self.unavailable = unavailable
        self.calls: list[dict] = []

    def generate_json(self, system, user, json_schema):
        self.calls.append({"system": system, "user": user, "schema": json_schema})
        if self.unavailable:
            raise LLMUnavailable("down")
        out = self.outputs.pop(0)
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResponse(text=text, model="scripted", prompt_tokens=10, completion_tokens=5)

    def health(self):
        return (not self.unavailable, "scripted")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(cache_dir=tmp_path / "cache", temp_dir=tmp_path / "tmp", cache_enabled=False,
                    whisper_model_path=tmp_path / "missing.bin", _env_file=None)
