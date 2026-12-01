import json

import httpx
import pytest

from little_things.config import Settings
from little_things.llm.base import LLMUnavailable
from little_things.llm.ollama import OllamaProvider


def _provider(handler):
    s = Settings(_env_file=None)
    return OllamaProvider(s, httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler))), s


def test_request_is_deterministic_and_schema_constrained():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"model": "m", "message": {"content": "{}"},
                                         "prompt_eval_count": 7, "eval_count": 3})

    p, s = _provider(handler)
    r = p.generate_json("sys", "user", {"type": "object"})
    assert seen["format"] == {"type": "object"} and seen["stream"] is False
    assert seen["options"]["temperature"] == 0 and seen["options"]["seed"] == s.llm_seed
    assert seen["options"]["num_ctx"] == s.llm_context_length
    assert (r.prompt_tokens, r.completion_tokens) == (7, 3)


def test_missing_model_is_unavailable():
    p, _ = _provider(lambda req: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(LLMUnavailable):
        p.generate_json("s", "u", {})


def test_connection_refused_is_unavailable():
    def handler(req):
        raise httpx.ConnectError("refused")

    p, _ = _provider(handler)
    with pytest.raises(LLMUnavailable):
        p.generate_json("s", "u", {})
