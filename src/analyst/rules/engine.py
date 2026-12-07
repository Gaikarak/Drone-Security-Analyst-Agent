"""Stateful YAML rules. Evaluation uses scenario time only; an LLM cannot fire an alert."""

from datetime import datetime, time
from typing import Any

from analyst.memory.baseline import Baseline
from analyst.memory.entities import EntityResolver
from analyst.memory.working import Presence, SceneState
from analyst.models import AlertDraft, Telemetry
from analyst.rules.alerts import recommendation_for


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def outside_window(ts: datetime, window: str) -> bool:
    start_s, end_s = window.split("-")
    start = _parse_hhmm(start_s)
    end = _parse_hhmm(end_s)
    current = ts.time()
    if start <= end:
        return current < start or current >= end
    return current >= end and current < start


def _schedule_allows(rule: dict[str, Any], ts: datetime, hours: dict[str, str]) -> bool:
    schedule = rule.get("schedule") or {}
    if schedule.get("after_hours"):
        return outside_window(ts, f"{hours['open']}-{hours['close']}")
    if "outside" in schedule:
        return outside_window(ts, schedule["outside"])
    if "inside" in schedule:
        return not outside_window(ts, schedule["inside"])
    return True


def _suppressed(rule: dict[str, Any], known: bool) -> bool:
    return bool(rule.get("suppress_if_known") and known)


def _evidence(presence: Presence, frame_id: str | None) -> list[str]:
    ids = list(presence.frame_ids)
    if frame_id and frame_id not in ids:
        ids.append(frame_id)
    return ids[:8]


class RuleEngine:
    def __init__(self, rules: list[dict[str, Any]], property_cfg: dict[str, Any], baseline: Baseline) -> None:
        self.rules = rules
        self.hours = property_cfg.get("hours", {"open": "06:00", "close": "20:00"})
        self.baseline = baseline
        self.heartbeat_gap_s = float(property_cfg.get("heartbeat_loss_s", 10))
        self.heartbeat_max_s = float(property_cfg.get("heartbeat_max_s", 120))
        self._last_telemetry_ts: datetime | None = None

    def evaluate(
        self,
        state: SceneState,
        entities: EntityResolver,
        telemetry: Telemetry | None,
        ts: datetime,
        frame_id: str | None = None,
    ) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        if telemetry is not None:
            drafts.extend(self._telemetry_rules(telemetry))
        drafts.extend(self._presence_rules(state, ts, frame_id))
        drafts.extend(self._repeat_rules(entities, ts, frame_id))
        drafts.extend(self._sequence_rules(entities))
        drafts.extend(self._activity_rules(state, ts))
        return drafts

    def _telemetry_rules(self, telemetry: Telemetry) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        if self._last_telemetry_ts is not None:
            gap = (telemetry.ts - self._last_telemetry_ts).total_seconds()
            if self.heartbeat_gap_s < gap <= self.heartbeat_max_s:
                drafts.append(
                    self._draft(
                        rule_id="HEARTBEAT_LOSS",
                        severity=self._severity("HEARTBEAT_LOSS", "high"),
                        ts=telemetry.ts,
                        entity_id=None,
                        zone=telemetry.zone,
                        detail=f"No telemetry for {gap:.0f}s (threshold {self.heartbeat_gap_s:.0f}s).",
                        evidence=[],
                        dedupe_key="HEARTBEAT_LOSS|drone|",
                    )
                )
        self._last_telemetry_ts = telemetry.ts
        for rule in self.rules:
            if rule.get("type") != "telemetry_threshold":
                continue
            when = rule["when"]
            metric = when["metric"]
            detail = ""
            if metric == "battery" and "below" in when and telemetry.battery < float(when["below"]):
                detail = f"Battery is {telemetry.battery:.0f}% (below {when['below']}%)."
            elif metric == "alt" and "above" in when and telemetry.alt > float(when["above"]):
                detail = f"Altitude is {telemetry.alt:.0f} (above {when['above']})."
            elif metric == "zone" and when.get("outside_property") and telemetry.zone is None:
                detail = "Drone position is outside the property polygon."
            else:
                continue
            drafts.append(
                self._draft(
                    rule_id=rule["id"],
                    severity=rule["severity"],
                    ts=telemetry.ts,
                    entity_id=None,
                    zone=telemetry.zone,
                    detail=detail,
                    evidence=[],
                    dedupe_key=f"{rule['id']}|drone|{telemetry.zone or ''}",
                )
            )
        return drafts

    def _presence_rules(self, state: SceneState, ts: datetime, frame_id: str | None) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        for presence in state.present():
            for rule in self.rules:
                kind = rule.get("type")
                if kind not in {"zone_dwell", "presence_in_window", "anomaly_vs_baseline"}:
                    continue
                if not _schedule_allows(rule, ts, self.hours):
                    continue
                if _suppressed(rule, presence.known):
                    continue
                when = rule.get("when") or {}
                if when.get("label") and when["label"] != presence.label:
                    continue
                if when.get("zone") and when["zone"] != presence.zone:
                    continue
                if kind == "zone_dwell":
                    dwell = (ts - presence.since).total_seconds()
                    if dwell < float(when.get("dwell_s", 0)):
                        continue
                    detail = f"Dwell {dwell:.0f}s (threshold {when['dwell_s']}s)."
                elif kind == "presence_in_window":
                    detail = "Present outside the operating window."
                elif not self.baseline.is_anomalous(presence.label, presence.zone, ts):
                    continue
                else:
                    detail = f"Hour {ts.hour:02d} is outside the seeded baseline for {presence.zone}."
                drafts.append(
                    self._draft(
                        rule_id=rule["id"],
                        severity=rule["severity"],
                        ts=ts,
                        entity_id=presence.entity_id,
                        zone=presence.zone,
                        detail=detail,
                        evidence=_evidence(presence, frame_id),
                        dedupe_key=f"{rule['id']}|{presence.entity_id}|{presence.zone}",
                    )
                )
        return drafts

    def _repeat_rules(
        self,
        entities: EntityResolver,
        ts: datetime,
        frame_id: str | None,
    ) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        for rule in self.rules:
            if rule.get("type") != "repeat_visit":
                continue
            when = rule.get("when") or {}
            for entity in entities.entities:
                if when.get("label") and entity.type != when["label"]:
                    continue
                if when.get("known") is False and entity.known:
                    continue
                if _suppressed(rule, entity.known):
                    continue
                if entity.visit_count < int(when.get("visits_gte", 2)):
                    continue
                zone = _entity_zone(entities, entity.entity_id)
                drafts.append(
                    self._draft(
                        rule_id=rule["id"],
                        severity=rule["severity"],
                        ts=ts,
                        entity_id=entity.entity_id,
                        zone=zone,
                        detail=f"Visit count is {entity.visit_count}.",
                        evidence=_latest_frames(entities, entity.entity_id, frame_id),
                        dedupe_key=f"{rule['id']}|{entity.entity_id}|{zone or ''}",
                    )
                )
        return drafts

    def _sequence_rules(self, entities: EntityResolver) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        for rule in self.rules:
            if rule.get("type") != "sequence":
                continue
            steps = rule["steps"]
            within = float(rule["within_s"])
            first_zone = steps[0]["zone"]
            second_zone = steps[1]["zone"]
            for entity in entities.entities:
                if any(step.get("label") and step["label"] != entity.type for step in steps):
                    continue
                sights = entities.sightings_for(entity.entity_id)
                matched = False
                for earlier in sights:
                    if matched or earlier.zone != first_zone:
                        continue
                    for later in sights:
                        delta = (later.ts - earlier.ts).total_seconds()
                        if later.zone != second_zone or delta < 0 or delta > within:
                            continue
                        drafts.append(
                            self._draft(
                                rule_id=rule["id"],
                                severity=rule["severity"],
                                ts=later.ts,
                                entity_id=entity.entity_id,
                                zone=second_zone,
                                detail=f"{first_zone} then {second_zone} within {delta:.0f}s.",
                                evidence=[earlier.frame_id, later.frame_id],
                                dedupe_key=f"{rule['id']}|{entity.entity_id}|{second_zone}",
                            )
                        )
                        matched = True
                        break
        return drafts

    def _activity_rules(self, state: SceneState, ts: datetime) -> list[AlertDraft]:
        drafts: list[AlertDraft] = []
        for rule in self.rules:
            if rule.get("type") != "activity_match":
                continue
            when = rule["when"]
            wanted = {item.lower() for item in when["activity_any"]}
            need = int(when.get("min_hits", 1))
            by_zone: dict[str | None, list] = {}
            for hit in state.recent_activities(within_s=float(when.get("window_s", 5)), ts=ts):
                if hit.name.lower() in wanted:
                    by_zone.setdefault(hit.zone, []).append(hit)
            for zone, hits in by_zone.items():
                frames: dict[str, object] = {}
                for hit in hits:
                    frames.setdefault(hit.frame_id, hit)
                if len(frames) < need:
                    continue
                ordered = list(frames.values())
                trigger = ordered[need - 1]
                names = sorted({hit.name for hit in hits})
                detail = (
                    f"Activity '{names[0]}' observed."
                    if len(names) == 1 and need == 1
                    else f"Activity {', '.join(repr(n) for n in names)} seen in {len(frames)} frames within "
                    f"{when.get('window_s', 5)}s."
                )
                drafts.append(
                    self._draft(
                        rule_id=rule["id"],
                        severity=rule["severity"],
                        ts=trigger.ts,
                        entity_id=None,
                        zone=zone,
                        detail=detail,
                        evidence=list(frames)[:8],
                        dedupe_key=f"{rule['id']}|activity|{zone or ''}",
                    )
                )
        return drafts

    def _severity(self, rule_id: str, default: str) -> str:
        for rule in self.rules:
            if rule["id"] == rule_id:
                return str(rule["severity"])
        return default

    def _draft(
        self,
        rule_id: str,
        severity: str,
        ts: datetime,
        entity_id: str | None,
        zone: str | None,
        detail: str,
        evidence: list[str],
        dedupe_key: str,
    ) -> AlertDraft:
        who = entity_id or "drone"
        where = zone or "unknown zone"
        evidence_text = ", ".join(evidence) if evidence else "telemetry"
        explanation = (
            f"{rule_id} ({severity}): {who} at {where} at {ts.strftime('%H:%M:%S')}. "
            f"{detail} Evidence frames: {evidence_text}."
        )
        return AlertDraft(
            rule_id=rule_id,
            severity=severity,
            ts=ts,
            entity_id=entity_id,
            zone=zone,
            explanation=explanation,
            recommended_action=recommendation_for(rule_id),
            evidence_frame_ids=evidence,
            dedupe_key=dedupe_key,
        )


def _entity_zone(entities: EntityResolver, entity_id: str) -> str | None:
    sights = entities.sightings_for(entity_id)
    if not sights:
        return None
    return sights[-1].zone


def _latest_frames(entities: EntityResolver, entity_id: str, frame_id: str | None) -> list[str]:
    ids = [row.frame_id for row in entities.sightings_for(entity_id)]
    if frame_id and frame_id not in ids:
        ids.append(frame_id)
    return ids[:8]
