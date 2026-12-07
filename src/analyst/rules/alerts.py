"""Dedupe, cooldown, and a single severity bump when a condition keeps holding."""

from analyst.models import Alert, AlertDraft

_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_NEXT = {0: "medium", 1: "high", 2: "critical", 3: "critical"}

RECOMMENDATIONS: dict[str, str] = {
    "LOITER_GATE": "Dispatch the guard to the main gate and ask the person to identify themselves.",
    "AFTER_HOURS_VEHICLE": "Confirm the vehicle is not on the allowlist before anyone approaches it.",
    "UNKNOWN_VEHICLE_REPEAT": "This unknown vehicle has returned. Confirm whether it should be allowlisted.",
    "FENCE_THEN_GATE": "Treat this as an intrusion. Send security to the main gate and review the fence frames.",
    "INTRUSION_ATTEMPT": "Possible break-in or climbing. Send security now and review the evidence frames.",
    "SAFETY_SMOKE":"Evacuate the area and contact emergency services. Hold the drone on the smoke.",
    "DRONE_BATTERY_LOW": "Return the drone to the dock now.",
    "GEOFENCE_BREACH": "Command return-to-home. The drone is outside the property boundary.",
    "ALTITUDE_DEVIATION": "Altitude is outside the mission band. Check the flight plan and bring it back.",
    "HEARTBEAT_LOSS": "Telemetry heartbeat was lost. Check the link and the dock.",
    "GARAGE_NIGHT_ANOMALY": "Garage activity is outside the normal pattern of life. Inspect before approaching.",
}


def recommendation_for(rule_id: str) -> str:
    return RECOMMENDATIONS.get(rule_id, "Review the evidence frames and acknowledge the alert.")


class AlertManager:
    def __init__(self, cooldown_s: float = 600.0, escalate_after_s: float = 300.0) -> None:
        self.cooldown_s = cooldown_s
        self.escalate_after_s = escalate_after_s
        self.alerts: list[Alert] = []
        self._by_key: dict[str, Alert] = {}
        self._seq = 0

    def accept(self, draft: AlertDraft, run_id: str | None = None) -> Alert | None:
        existing = self._by_key.get(draft.dedupe_key)
        if existing is None:
            self._seq += 1
            alert = Alert(
                alert_id=f"a{self._seq}",
                rule_id=draft.rule_id,
                severity=draft.severity,
                ts=draft.ts,
                entity_id=draft.entity_id,
                zone=draft.zone,
                explanation=draft.explanation,
                recommended_action=draft.recommended_action,
                evidence_frame_ids=list(draft.evidence_frame_ids),
                dedupe_key=draft.dedupe_key,
                status="open",
                run_id=run_id,
            )
            self._by_key[draft.dedupe_key] = alert
            self.alerts.append(alert)
            return alert
        elapsed = (draft.ts - existing.ts).total_seconds()
        if elapsed < self.escalate_after_s:
            return None
        if elapsed > self.cooldown_s:
            return None
        if _RANK[existing.severity] >= _RANK["critical"]:
            return None
        previous = existing.severity
        existing.severity = _NEXT[_RANK[existing.severity]]
        existing.explanation = existing.explanation.replace(f"({previous})", f"({existing.severity})", 1)
        existing.status = "escalated"
        if "Escalated" not in existing.explanation:
            existing.explanation += " Escalated because the condition continued."
        for frame_id in draft.evidence_frame_ids:
            if frame_id not in existing.evidence_frame_ids:
                existing.evidence_frame_ids.append(frame_id)
        return existing
