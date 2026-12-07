"""M6: golden questions answered offline. Assert counts and citations, never model prose."""

import json

from analyst.agent.agent import NOTHING, _is_grounded, ask


def _ask(client, run_id, question):
    response = client.post("/ask", json={"run_id": run_id, "question": question})
    assert response.status_code == 200
    return response.json()


def test_f150_enter_count(client):
    body = _ask(client, "s01_truck_twice", "How many times did the F150 enter?")
    assert " 2 times" in body["answer"]
    assert "09:00:00" in body["answer"] and "15:00:00" in body["answer"]
    assert body["frame_ids"] == ["s01_truck_twice-0001", "s01_truck_twice-0002"]


def test_objects_listed_from_sql(client):
    body = _ask(client, "s01_truck_twice", "What objects were in the video?")
    assert "vehicle x1" in body["answer"] and "Blue Ford F150" in body["answer"]
    assert body["frame_ids"]


def test_missing_object_is_not_invented(client):
    for question in ("Was there a helicopter?", "How many times did the bulldozer enter?", "Show me the zebra"):
        body = _ask(client, "s01_truck_twice", question)
        assert body["answer"] == NOTHING and body["frame_ids"] == [], question


def test_truck_presence_cites_frames(client):
    body = _ask(client, "s01_truck_twice", "Was there a truck in the video?")
    assert body["frame_ids"] and "s01_truck_twice-0001" in body["answer"]


def test_alert_questions(client):
    body = _ask(client, "s02_loiter_gate", "Should the guard respond to any alert?")
    assert "LOITER_GATE" in body["answer"] and "Dispatch" in body["answer"] and body["frame_ids"]
    count = _ask(client, "s09_alert_storm", "How many alerts were there?")
    assert count["answer"].startswith("1 alert:")
    none = _ask(client, "s03_known_staff", "Are there any alerts?")
    assert none["frame_ids"] == [] and "no alerts" in none["answer"]


def test_s05_summary_mentions_fence_gate_and_critical(client):
    body = _ask(client, "s05_fence_then_gate", "Give me a summary of what happened")
    text = body["answer"].lower()
    assert "fence" in text and "gate" in text and "critical" in text


def test_empty_run_says_nothing_matched(client):
    body = _ask(client, "s07_battery_geofence", "What objects were in the video?")
    assert body["answer"] == NOTHING


def test_agent_cannot_write_alerts():
    import analyst.agent.tools as tools

    assert not [name for name in dir(tools) if name.startswith(("create", "fire", "write", "set_"))]


def test_rephrase_guard_rejects_new_facts():
    draft = "Blue Ford F150 entered 2 times at 09:00:00, 15:00:00 (frames s01-0001, s01-0002)."
    assert _is_grounded(draft, "The Blue Ford F150 came in 2 times: 09:00:00, 15:00:00 (s01-0001, s01-0002).")
    assert not _is_grounded(draft, "The Blue Ford F150 entered 3 times at 09:00:00, 15:00:00.")
    assert not _is_grounded(draft, "")


def test_suspicious_question_is_answered_from_rules(client):
    body = _ask(client, "s02_loiter_gate", "what is suspicious, did someone intrude?")
    assert "LOITER_GATE" in body["answer"] and "Dispatch" in body["answer"]
    assert body["frame_ids"] and body["tool_trace"] == ["assess_threat"]
    quiet = _ask(client, "s03_known_staff", "is anything suspicious?")
    assert quiet["answer"] != NOTHING and "No alert rules fired" in quiet["answer"] and quiet["frame_ids"]


def _fake_client(tmp_path, reply):
    from analyst.llm.openrouter import OpenRouterClient

    calls = []

    def transport(payload):
        calls.append(payload)
        return {"choices": [{"message": {"content": json.dumps(reply)}}]}

    return OpenRouterClient("test-key", tmp_path, budget=10, transport=transport), calls


def test_deep_mode_accepts_a_grounded_llm_answer(client, tmp_path):
    reply = {"answer": "One person stayed at the gate (s02_loiter_gate-0001).", "frame_ids": ["s02_loiter_gate-0001"]}
    fake, calls = _fake_client(tmp_path, reply)
    answer = ask(client.app.state.indexer, "s02_loiter_gate", "intruder?", fake, deep=True)
    assert answer.tool_trace == ["run_context", "llm"] and answer.frame_ids == ["s02_loiter_gate-0001"]
    assert len(calls) == 1


def test_deep_mode_discards_an_answer_that_cites_unknown_evidence(client, tmp_path):
    for reply in (
        {"answer": "Someone climbed the fence (s02_loiter_gate-0999).", "frame_ids": ["s02_loiter_gate-0999"]},
        {"answer": "At 23:59:59 a person left.", "frame_ids": []},
    ):
        fake, _ = _fake_client(tmp_path / str(len(reply["answer"])), reply)
        answer = ask(client.app.state.indexer, "s02_loiter_gate", "intruder?", fake, deep=True)
        assert answer.tool_trace == ["assess_threat"] and "LOITER_GATE" in answer.answer


def test_deep_mode_never_overrides_exact_intents(client, tmp_path):
    fake, calls = _fake_client(tmp_path, {"answer": "7 times", "frame_ids": []})
    answer = ask(client.app.state.indexer, "s01_truck_twice", "How many times did the F150 enter?", fake, deep=True)
    assert " 2 times" in answer.answer and answer.tool_trace == ["entity_timeline"]
    assert not any("CONTEXT (JSON" in json.dumps(call) for call in calls)


def test_ask_signature_offline(client):
    indexer = client.app.state.indexer
    assert ask(indexer, "s01_truck_twice", "How many times did the F150 enter?").tool_trace == ["entity_timeline"]