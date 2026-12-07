"""Orchestrate one scenario on a virtual clock. Same file in, same alerts out."""

import asyncio
import hashlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from analyst.ingest.gate import FrameGate
from analyst.ingest.scenario import Scenario, iter_events
from analyst.ingest.zones import GeoZones
from analyst.memory.baseline import Baseline
from analyst.memory.entities import EntityResolver
from analyst.memory.summarizer import build_summaries
from analyst.memory.working import SceneState
from analyst.models import Frame, FrameRecord, Telemetry
from analyst.perception.base import Perceiver
from analyst.rules.alerts import AlertManager
from analyst.rules.engine import RuleEngine


@dataclass
class RunResult:
    run_id: str
    scenario_id: str
    frames: list[FrameRecord] = field(default_factory=list)
    telemetry: list[Telemetry] = field(default_factory=list)
    entities: list = field(default_factory=list)
    visits: list = field(default_factory=list)
    sightings: list = field(default_factory=list)
    alerts: list = field(default_factory=list)
    summaries: list = field(default_factory=list)
    stream: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def run_scenario(
    scenario: Scenario,
    zones: GeoZones,
    perceiver: Perceiver,
    rules: list[dict],
    property_cfg: dict,
    known_entities: list[dict],
    run_id: str,
) -> RunResult:
    return asyncio.run(
        _run(
            scenario,
            zones,
            perceiver,
            rules,
            property_cfg,
            known_entities,
            run_id,
        )
    )


async def _run(
    scenario: Scenario,
    zones: GeoZones,
    perceiver: Perceiver,
    rules: list[dict],
    property_cfg: dict,
    known_entities: list[dict],
    run_id: str,
) -> RunResult:
    resolver = EntityResolver(
        known_entities,
        visit_gap_s=float(property_cfg.get("visit_gap_s", 1800)),
    )
    scene = SceneState(presence_ttl_s=float(property_cfg.get("presence_ttl_s", 90)))
    engine = RuleEngine(rules, property_cfg, Baseline(property_cfg.get("baseline") or {}))
    manager = AlertManager()
    gate = FrameGate(heartbeat_s=float(property_cfg.get("gate", {}).get("heartbeat_s", 30)))
    result = RunResult(run_id=run_id, scenario_id=scenario.id)
    processed = 0
    gated = 0
    last_obs = None
    last_ref: str | None = None
    current_telemetry: Telemetry | None = None

    for event in iter_events(scenario, zones):
        if isinstance(event, Telemetry):
            event.run_id = run_id
            current_telemetry = event
            result.telemetry.append(event)
            scene.tick(event.ts)
            for draft in engine.evaluate(scene, resolver, event, event.ts, frame_id=None):
                alert = manager.accept(draft, run_id=run_id)
                if alert is not None and alert.alert_id not in {item.alert_id for item in result.alerts}:
                    result.alerts.append(alert)
                    result.stream.append({"type": "alert", "alert": alert.model_dump(mode="json")})
            result.stream.append(
                {
                    "type": "telemetry",
                    "telemetry": event.model_dump(mode="json"),
                }
            )
            continue

        record, last_obs, last_ref, did_process = await _consume_frame(
            event,
            run_id,
            perceiver,
            current_telemetry,
            scene,
            resolver,
            gate,
            last_obs,
            last_ref,
        )
        result.frames.append(record)
        if did_process:
            processed += 1
        else:
            gated += 1
        result.stream.append(
            {
                "type": "frame",
                "frame": record.model_dump(mode="json"),
            }
        )
        for draft in engine.evaluate(scene, resolver, None, event.ts, frame_id=event.frame_id):
            alert = manager.accept(draft, run_id=run_id)
            if alert is not None:
                _upsert_alert(result, alert)

    result.entities = resolver.entities
    result.visits = resolver.visits
    result.sightings = resolver.sightings
    result.alerts = manager.alerts
    result.summaries = build_summaries(
        run_id,
        result.frames,
        result.alerts,
        result.entities,
        result.sightings,
    )
    total = len(result.frames) or 1
    result.stats = {
        "frames": len(result.frames),
        "processed": processed,
        "gated": gated,
        "pass_rate": processed / total,
        "telemetry": len(result.telemetry),
        "alerts": len(result.alerts),
    }
    if result.summaries:
        result.stream.append(
            {"type": "summary", "summary": result.summaries[-1].model_dump(mode="json")}
        )
    return result


async def _consume_frame(
    frame: Frame,
    run_id: str,
    perceiver: Perceiver,
    telemetry: Telemetry | None,
    scene: SceneState,
    resolver: EntityResolver,
    gate: FrameGate,
    last_obs,
    last_ref: str | None,
):
    token = _frame_token(frame)
    scene.tick(frame.ts)
    process = gate.allow(token, frame.ts)
    if process:
        obs = await perceiver.perceive(frame, telemetry, scene)
        if obs.confidence < 0.4:
            obs.detections = []
            obs.activities = []
        scene.apply_observation_meta(obs)
        label_counts = Counter(item.label for item in obs.detections)
        for detection in obs.detections:
            zone = detection.zone or frame.zone or "property"
            entity = resolver.resolve(detection, frame.ts, zone, frame.frame_id, peers=label_counts[detection.label])
            scene.note_entity(
                entity.entity_id,
                entity.type,
                zone,
                frame.ts,
                frame.frame_id,
                entity.known,
            )
        for activity in obs.activities:
            scene.note_activity(activity, frame.zone or detection_zone(obs), frame.ts, frame.frame_id)
        last_obs = obs
        last_ref = frame.frame_id
    obs_for_record = last_obs
    zone = frame.zone
    if obs_for_record and obs_for_record.detections:
        zone = obs_for_record.detections[0].zone or zone
    record = FrameRecord(
        frame_id=frame.frame_id,
        run_id=run_id,
        ts=frame.ts,
        source=frame.source,
        image_path=frame.image_path,
        caption=obs_for_record.caption if obs_for_record else "",
        objects=list(obs_for_record.detections) if obs_for_record else [],
        zone=zone,
        scene_changed=bool(obs_for_record.scene_changed) if obs_for_record else False,
        gated=not process,
        observation_ref=last_ref,
        telemetry_id=telemetry.id if telemetry else None,
    )
    return record, last_obs, last_ref, process


def _frame_token(frame: Frame) -> str:
    if frame.text:
        return frame.text
    if frame.image_path:
        path = Path(frame.image_path)
        if path.is_file():
            return hashlib.sha256(path.read_bytes()).hexdigest()
        return frame.image_path
    return frame.frame_id


def detection_zone(obs) -> str | None:
    if obs.detections and obs.detections[0].zone:
        return obs.detections[0].zone
    return None


def _upsert_alert(result: RunResult, alert) -> None:
    for index, existing in enumerate(result.alerts):
        if existing.alert_id == alert.alert_id:
            result.alerts[index] = alert
            result.stream.append({"type": "alert", "alert": alert.model_dump(mode="json")})
            return
    result.alerts.append(alert)
    result.stream.append({"type": "alert", "alert": alert.model_dump(mode="json")})
