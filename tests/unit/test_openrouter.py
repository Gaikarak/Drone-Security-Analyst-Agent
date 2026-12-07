"""M7 without a network: fake transport, cache, budget, validation."""

import asyncio
import json
from datetime import datetime

import pytest

from analyst.llm.openrouter import FREE_MODELS, BudgetError, OfflineError, OpenRouterClient
from analyst.memory.working import SceneState
from analyst.models import Frame
from analyst.perception.vlm import OBSERVATION_SCHEMA, VlmPerceiver, load_clip_observations

GOOD = {
    "caption": "A grey sedan is parked on the driveway.",
    "detections": [{"label": "car", "color": "grey", "make": "", "model": ""}],
    "activities": [],
}


def _reply(payload):
    return {"choices": [{"message": {"content": json.dumps(payload) if isinstance(payload, dict) else payload}}]}


class Fake:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, payload):
        self.calls.append(payload)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _client(tmp_path, fake, **kw):
    return OpenRouterClient("key", tmp_path, transport=fake, today=lambda: "2026-06-01", **kw)


def test_only_free_models():
    assert all(m.endswith(":free") for m in FREE_MODELS)
    with pytest.raises(ValueError):
        OpenRouterClient("k", __import__("pathlib").Path("x_cache"), models=["openai/gpt-4o"])


def test_request_shape(tmp_path):
    fake = Fake(_reply(GOOD))
    _client(tmp_path, fake).complete_json("p", OBSERVATION_SCHEMA, b"img")
    sent = fake.calls[0]
    assert sent["model"] == FREE_MODELS[0]
    assert sent["provider"] == {"require_parameters": True}
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_second_call_is_a_cache_hit(tmp_path):
    fake = Fake(_reply(GOOD), _reply(GOOD))
    client = _client(tmp_path, fake)
    assert client.complete_json("p", OBSERVATION_SCHEMA, b"img") == GOOD
    assert client.complete_json("p", OBSERVATION_SCHEMA, b"img") == GOOD
    assert len(fake.calls) == 1 and client.http_calls == 1
    client.complete_json("p", OBSERVATION_SCHEMA, b"other-image")  # different image: different key
    assert len(fake.calls) == 2


def test_no_key_and_no_cache_is_offline(tmp_path):
    with pytest.raises(OfflineError):
        OpenRouterClient(None, tmp_path).complete_json("p", {}, None)


def test_budget_is_enforced_and_persisted(tmp_path):
    fake = Fake(*[_reply(GOOD)] * 5)
    client = _client(tmp_path, fake, budget=2)
    client.complete_json("a", {}, None)
    client.complete_json("b", {}, None)
    with pytest.raises(BudgetError):
        client.complete_json("c", {}, None)
    again = _client(tmp_path, Fake(), budget=2)  # a fresh client reads the persisted counter
    assert again.used == 2
    with pytest.raises(BudgetError):
        again.complete_json("d", {}, None)
    next_day = OpenRouterClient("k", tmp_path, transport=Fake(_reply(GOOD)), today=lambda: "2026-06-02", budget=2)
    assert next_day.used == 0


def test_rate_limit_falls_back_once_then_stops(tmp_path):
    from urllib.error import HTTPError

    limited = HTTPError("u", 429, "Too Many Requests", {}, None)
    fake = Fake(limited, _reply(GOOD))
    client = _client(tmp_path, fake)
    assert client.complete_json("p", {}, None) == GOOD
    assert [c["model"] for c in fake.calls] == FREE_MODELS[:2]
    dead = _client(tmp_path / "x", Fake(limited, limited, _reply(GOOD)))
    with pytest.raises(RuntimeError):
        dead.complete_json("p", {}, None)  # two attempts max, never reaches the third reply


def _perceive(client, scene=None):
    frame = Frame(frame_id="c-1", ts=datetime(2026, 6, 1, 9), source="video")
    return asyncio.run(VlmPerceiver(client).perceive(frame, None, scene or SceneState()))


def test_vlm_maps_to_observation(tmp_path):
    obs = _perceive(_client(tmp_path, Fake(_reply(GOOD))))
    assert obs.detections[0].label == "vehicle" and obs.detections[0].attrs == {"kind": "car", "color": "grey"}
    assert obs.confidence >= 0.4


def test_activity_vocabulary_is_closed_and_aliases_are_normalised():
    from analyst.perception.vlm import VlmObservation, to_observation

    parsed = VlmObservation(caption="x", activities=["Scaling", "prying", "forced_entry", "Smoke", "dancing", ""])
    assert to_observation(parsed).activities == ["climbing", "forced_entry", "smoke"]


def test_bad_json_retries_once_then_low_confidence_without_detections(tmp_path):
    fake = Fake(_reply("not json at all"), _reply({"caption": "", "detections": "oops"}))
    obs = _perceive(_client(tmp_path, fake))
    assert len(fake.calls) == 2
    assert obs.detections == [] and obs.confidence < 0.4


def test_invalid_response_is_never_cached(tmp_path):
    fake = Fake(_reply({"nope": 1}), _reply(GOOD))
    client = _client(tmp_path, fake)
    assert _perceive(client).detections  # second model gave a valid answer
    assert len(list(tmp_path.glob("*.json"))) == 2  # budget.json + exactly one cache entry


def test_offline_vlm_degrades_quietly(tmp_path):
    obs = _perceive(OpenRouterClient(None, tmp_path))
    assert obs.detections == [] and obs.confidence < 0.4


def test_committed_clip_captions_load():
    from analyst.config import ROOT

    rows = load_clip_observations(ROOT / "data" / "clip_observations.fixture.json")
    assert rows and all("caption" in row for row in rows)