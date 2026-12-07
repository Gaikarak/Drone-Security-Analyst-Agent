"""Needs OPENROUTER_API_KEY and spends one free request. Run with: python -m pytest -m live"""

import os

import pytest

from analyst.llm.openrouter import OpenRouterClient

pytestmark = pytest.mark.live


@pytest.mark.skipif(not os.environ.get("OPENROUTER_API_KEY"), reason="no OPENROUTER_API_KEY")
def test_one_free_text_call(tmp_path):
    client = OpenRouterClient(os.environ["OPENROUTER_API_KEY"], tmp_path, budget=2)
    schema = {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
        "additionalProperties": False,
    }
    reply = client.complete_json('Reply with JSON {"ok": true}', schema)
    assert isinstance(reply, dict)