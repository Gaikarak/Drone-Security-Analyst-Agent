"""M6: golden questions answered offline. Assert counts and citations, never model prose."""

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


def test_ask_signature_offline(client):
    indexer = client.app.state.indexer
    assert ask(indexer, "s01_truck_twice", "How many times did the F150 enter?").tool_trace == ["entity_timeline"]