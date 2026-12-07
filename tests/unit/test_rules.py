"""S1-S10 expected-versus-actual, driven by the `expected:` block of each scenario file."""

from datetime import datetime

import pytest

from analyst.ingest.scenario import load_scenario
from analyst.models import AlertDraft
from analyst.rules.alerts import AlertManager

IDS = [
    "s01_truck_twice", "s02_loiter_gate", "s03_known_staff", "s04_after_hours_vehicle", "s05_fence_then_gate",
    "s06_smoke", "s07_battery_geofence", "s08_heartbeat_loss", "s09_alert_storm", "s10_static_gate",
]


@pytest.mark.parametrize("scenario_id", IDS)
def test_scenario_matches_expected(config, run, scenario_id):
    expected = load_scenario(config.scenario_path(scenario_id)).expected
    result = run(scenario_id)
    assert sorted({a.rule_id for a in result.alerts}) == sorted(expected.get("alert_rules", []))
    if "alert_count" in expected:
        assert len(result.alerts) == expected["alert_count"]
    if "severity" in expected:
        assert {a.severity for a in result.alerts} == {expected["severity"]}
    if "status" in expected:
        assert {a.status for a in result.alerts} == {expected["status"]}
    if "alert_time" in expected:
        assert result.alerts[0].ts.strftime("%H:%M:%S") == expected["alert_time"]
    if "entity_count" in expected:
        assert len(result.entities) == expected["entity_count"]
    if "visit_count" in expected:
        assert result.entities[0].visit_count == expected["visit_count"]
    if "label_text" in expected:
        assert result.entities[0].label_text == expected["label_text"]
    if "telemetry_count" in expected:
        assert len(result.telemetry) == expected["telemetry_count"]
    if "frame_count" in expected:
        assert len(result.frames) == expected["frame_count"]
    if "max_pass_rate" in expected:
        assert result.stats["pass_rate"] < expected["max_pass_rate"]
    # every alert carries an explanation naming rule + evidence, and a template action
    for alert in result.alerts:
        assert alert.rule_id in alert.explanation and alert.recommended_action
        assert alert.dedupe_key.startswith(alert.rule_id)


def test_s02_fires_once_high_near_midnight(run):
    (alert,) = run("s02_loiter_gate").alerts
    assert alert.severity == "high" and alert.ts == datetime(2026, 6, 1, 0, 1, 0)
    assert alert.evidence_frame_ids


def test_s03_staff_car_suppressed(run):
    assert run("s03_known_staff").alerts == []


def test_s04_both_rules_with_garage_baseline(run):
    rules = {a.rule_id: a for a in run("s04_after_hours_vehicle").alerts}
    assert set(rules) == {"AFTER_HOURS_VEHICLE", "GARAGE_NIGHT_ANOMALY"}
    assert rules["GARAGE_NIGHT_ANOMALY"].zone == "garage"


def test_s05_sequence_bound_to_one_entity(run):
    (alert,) = run("s05_fence_then_gate").alerts
    assert alert.severity == "critical" and alert.entity_id == "e1"
    assert len(alert.evidence_frame_ids) == 2


def test_s08_gap_of_15_seconds(run):
    (alert,) = run("s08_heartbeat_loss").alerts
    assert alert.rule_id == "HEARTBEAT_LOSS" and "15s" in alert.explanation


def test_s09_one_escalated_alert_not_hundreds(run):
    result = run("s09_alert_storm")
    assert len(result.alerts) == 1
    assert result.alerts[0].severity == "critical" and result.alerts[0].status == "escalated"
    assert "(critical)" in result.alerts[0].explanation and "(high)" not in result.alerts[0].explanation


def _intrusion_drafts(config, hits):
    from analyst.memory.baseline import Baseline
    from analyst.memory.entities import EntityResolver
    from analyst.memory.working import SceneState
    from analyst.rules.engine import RuleEngine

    engine = RuleEngine(config.rules, config.property, Baseline({}))
    state, resolver = SceneState(), EntityResolver([])
    out = []
    for second, name in hits:
        ts = datetime(2026, 6, 1, 2, 0, second)
        state.note_activity(name, "perimeter_fence", ts, f"f{second}")
        out.extend(d for d in engine.evaluate(state, resolver, None, ts, f"f{second}") if d.rule_id == "INTRUSION_ATTEMPT")
    return out


def test_one_climbing_frame_is_not_an_intrusion(config):
    assert _intrusion_drafts(config, [(1, "climbing")]) == []


def test_two_frames_of_climbing_or_forcing_fire_critical_with_both_frames(config):
    (first, *_) = _intrusion_drafts(config, [(1, "forced_entry"), (3, "climbing")])
    assert first.severity == "critical" and first.zone == "perimeter_fence"
    assert first.evidence_frame_ids == ["f1", "f3"] and first.ts == datetime(2026, 6, 1, 2, 0, 3)


def test_hits_too_far_apart_do_not_fire(config):
    assert _intrusion_drafts(config, [(1, "climbing"), (30, "climbing")]) == []


def test_alert_manager_dedupes_inside_cooldown():
    manager = AlertManager(cooldown_s=600, escalate_after_s=300)

    def draft(second):
        return AlertDraft(
            rule_id="R", severity="medium", ts=datetime(2026, 6, 1, 0, 0, 0).replace(second=second % 60,
            minute=second // 60), explanation="x R", recommended_action="y", dedupe_key="R|e1|gate",
        )

    first = manager.accept(draft(0))
    assert first is not None
    assert manager.accept(draft(10)) is None  # inside escalate window: nothing new
    escalated = manager.accept(draft(400))
    assert escalated is first and first.severity == "high" and first.status == "escalated"
    assert len(manager.alerts) == 1
    assert manager.accept(draft(1000)) is None  # past cooldown: silent, never a second row