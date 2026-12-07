from datetime import datetime, timedelta

import pytest

from analyst.ingest.gate import plan_frames, should_process
from analyst.memory.working import SceneState
from analyst.models import Frame
from analyst.perception.text_scene import TextScenePerceiver, label_text_from, parse_line


def _perceive(text, zone=None):
    frame = Frame(frame_id="f1", ts=datetime(2026, 6, 1, 9, 0), text=text, zone=zone)
    import asyncio

    return asyncio.run(TextScenePerceiver(mode="regex").perceive(frame, None, SceneState()))


def test_vehicle_grammar():
    obs = _perceive("blue Ford F150 at main_gate")
    det = obs.detections[0]
    assert det.label == "vehicle" and det.zone == "main_gate"
    assert det.attrs["color"] == "blue" and det.attrs["make"] == "Ford" and det.attrs["model"] == "F150"
    assert obs.caption == _perceive("blue Ford F150 at main_gate").caption  # stable text


def test_simple_and_activity_and_empty():
    assert _perceive("person at perimeter_fence").detections[0].label == "person"
    assert _perceive("smoke at warehouse").activities == ["smoke"]
    assert _perceive("activity: smoke").activities == ["smoke"]
    assert _perceive("empty dock", zone="dock").detections == []


def test_unparseable_line_is_low_confidence():
    obs = parse_line("gibberish nonsense", None, "09:00")
    assert obs.confidence < 0.4 and obs.detections == []


def test_label_text():
    assert label_text_from("vehicle", {"color": "blue", "make": "Ford", "model": "F150"}) == "Blue Ford F150"


def test_llm_mode_refuses_to_run_silently():
    with pytest.raises(ValueError):
        TextScenePerceiver(mode="bogus")


def test_should_process_rules():
    t0 = datetime(2026, 6, 1, 12, 0)
    assert should_process(None, "a", 30, None, t0)
    assert not should_process("a", " A ", 30, t0, t0 + timedelta(seconds=5))  # normalised equality
    assert should_process("a", "b", 30, t0, t0 + timedelta(seconds=1))
    assert should_process("a", "a", 30, t0, t0 + timedelta(seconds=30))  # heartbeat


def test_thousand_identical_frames_gate_but_stay_indexable(run):
    result = run("s10_static_gate")
    assert result.stats["frames"] == 1000
    assert len(result.frames) == 1000
    assert result.stats["pass_rate"] < 0.15
    gated = [f for f in result.frames if f.gated]
    assert gated and all(f.observation_ref for f in gated)
    assert all(f.caption for f in result.frames)


def test_plan_frames_keeps_every_sample():
    t0 = datetime(2026, 6, 1)
    records = plan_frames([(t0 + timedelta(seconds=i), "same") for i in range(100)], heartbeat_s=30)
    assert len(records) == 100
    assert sum(r["process"] for r in records) == 4