from datetime import datetime

from analyst.ingest.scenario import iter_events, iter_frames, load_scenario
from analyst.ingest.zones import zone_at
from analyst.models import Frame, Telemetry


def test_s01_frames_and_telemetry(config):
    scenario = load_scenario(config.scenario_path("s01_truck_twice"))
    frames = list(iter_frames(scenario))
    assert [f.ts for f in frames] == [datetime(2026, 6, 1, 9, 0), datetime(2026, 6, 1, 15, 0)]
    assert all(f.zone == "main_gate" for f in frames)
    events = list(iter_events(scenario, config.zones))
    telemetry = [e for e in events if isinstance(e, Telemetry)]
    assert len(telemetry) == 10
    gaps = {(b.ts - a.ts).total_seconds() for a, b in zip(telemetry[:5], telemetry[1:5], strict=False)}
    assert gaps == {1.0}  # 1 Hz


def test_replay_order_is_stable(config):
    scenario = load_scenario(config.scenario_path("s01_truck_twice"))
    first = [(type(e).__name__, e.ts) for e in iter_events(scenario, config.zones)]
    second = [(type(e).__name__, e.ts) for e in iter_events(scenario, config.zones)]
    assert first == second
    assert first == sorted(first, key=lambda row: row[1])
    # telemetry at a shared timestamp comes before the frame
    assert first[0][0] == "Telemetry"
    assert isinstance(next(e for e in iter_events(scenario, config.zones) if isinstance(e, Frame)), Frame)


def test_s10_is_one_line_repeated(config):
    scenario = load_scenario(config.scenario_path("s10_static_gate"))
    assert len(scenario.frames) == 1 and scenario.frames[0].repeat == 1000
    assert len(list(iter_frames(scenario))) == 1000


def test_zone_lookup(config):
    inside = config.zones.centroid("main_gate")
    assert zone_at(*inside, config.zones) == "main_gate"
    assert zone_at(500.0, 500.0, config.zones) is None  # geofence


def test_no_wall_clock_in_pipeline():
    import pathlib

    src = pathlib.Path(__file__).resolve().parents[2] / "src" / "analyst"
    for path in (src / "pipeline.py", *(src / "rules").glob("*.py"), *(src / "memory").glob("*.py")):
        assert "datetime.now" not in path.read_text(encoding="utf-8"), path