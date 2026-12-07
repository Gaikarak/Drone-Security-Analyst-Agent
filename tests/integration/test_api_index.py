"""M5: replay, hybrid search, exact counts, and the HTTP surface. No network."""

import json


def test_seeded_runs_listed(client):
    runs = client.get("/runs").json()
    assert len(runs) == 10
    assert client.get("/health").json()["ok"] is True


def test_post_runs_replays_s01(client):
    body = client.post("/runs", json={"scenario_id": "s01_truck_twice"}).json()
    assert body["run_id"] == "s01_truck_twice" and body["stats"]["frames"] == 2
    assert client.post("/runs", json={"scenario_id": "nope"}).status_code == 404
    assert client.post("/runs", json={"scenario_id": "../config/property"}).status_code == 404


def test_trucks_between_9_and_16(client):
    rows = client.get(
        "/runs/s01_truck_twice/frames",
        params={"label": "truck", "t_from": "2026-06-01T09:00:00", "t_to": "2026-06-01T16:00:00"},
    ).json()
    assert [r["ts"][11:16] for r in rows] == ["09:00", "15:00"]
    narrow = client.get(
        "/runs/s01_truck_twice/frames",
        params={"label": "truck", "t_from": "2026-06-01T10:00:00", "t_to": "2026-06-01T14:00:00"},
    ).json()
    assert narrow == []


def test_entity_timeline_has_two_visits(client):
    (entity,) = client.get("/runs/s01_truck_twice/entities").json()
    assert entity["visit_count"] == 2 and entity["label_text"] == "Blue Ford F150"
    assert len(client.get("/runs/s01_truck_twice/visits").json()) == 2


def test_s02_alert_list_has_one_row(client):
    alerts = client.get("/runs/s02_loiter_gate/alerts").json()
    assert len(alerts) == 1 and alerts[0]["rule_id"] == "LOITER_GATE" and alerts[0]["severity"] == "high"
    assert alerts[0]["evidence_frame_ids"]


def test_text_search_and_zone_filter(client):
    hits = client.get("/runs/s01_truck_twice/frames", params={"q": "F150"}).json()
    assert len(hits) == 2
    assert client.get("/runs/s01_truck_twice/frames", params={"q": "helicopter"}).json() == []
    assert len(client.get("/runs/s01_truck_twice/frames", params={"zone": "main_gate"}).json()) == 2
    assert client.get("/runs/s01_truck_twice/frames", params={"zone": "dock"}).json() == []


def test_gated_frames_are_indexed_with_pointer(client):
    rows = client.get("/runs/s10_static_gate/frames", params={"limit": 2000}).json()
    assert len(rows) == 1000
    gated = [r for r in rows if r["gated"]]
    assert len(gated) > 900 and all(r["observation_ref"] for r in gated)


def test_summary_levels_and_telemetry(client):
    assert "main_gate" in client.get("/runs/s05_fence_then_gate/summary").json()["text"]
    assert client.get("/runs/s01_truck_twice/summary", params={"level": 1}).status_code == 200
    assert len(client.get("/runs/s01_truck_twice/telemetry").json()) == 10


def test_sse_replay(client):
    with client.stream("GET", "/stream", params={"run_id": "s02_loiter_gate"}) as response:
        lines = [ln for ln in response.iter_lines() if ln.startswith("data: ")]
    events = [json.loads(ln[6:]) for ln in lines]
    kinds = [e["type"] for e in events]
    assert kinds[-1] == "done" and "frame" in kinds and "alert" in kinds


def test_unknown_run_and_bad_input(client):
    assert client.get("/runs/missing/alerts").status_code == 404
    assert client.get("/runs/s01_truck_twice/frames", params={"t_from": "garbage"}).status_code == 422
    assert client.post("/ask", json={"run_id": "missing", "question": "hi"}).status_code == 404


def test_dashboard_root_responds(client):
    assert client.get("/").status_code == 200