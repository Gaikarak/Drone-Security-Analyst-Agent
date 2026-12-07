"""Regex parser for scripted frames. Tests force this path so they stay offline."""

import re

from analyst.memory.working import SceneState
from analyst.models import Detection, Frame, Observation, Telemetry

COLORS = "red|blue|white|black|silver|grey|gray|green|yellow"
ACTIVITIES = "smoke|fire|flames"
ZONES = "main_gate|garage|perimeter_fence|warehouse|dock|property"

_ACTIVITY = re.compile(
    rf"(?:activity:\s*)?(?P<activity>{ACTIVITIES})\b(?:\s+at\s+(?P<zone>{ZONES}))?",
    re.IGNORECASE,
)
_VEHICLE = re.compile(
    rf"^(?P<color>{COLORS})\s+(?P<make>[A-Za-z]+)\s+(?P<model>[A-Za-z0-9]+)\s+at\s+(?P<zone>{ZONES})$",
    re.IGNORECASE,
)
_SIMPLE = re.compile(
    rf"^(?P<label>person|truck|car|vehicle)\s+at\s+(?P<zone>{ZONES})$",
    re.IGNORECASE,
)
_EMPTY = re.compile(rf"^empty(?:\s+(?P<zone>{ZONES}))?$", re.IGNORECASE)
_UNKNOWN = re.compile(
    rf"^unknown\s+(?P<label>person|truck|car|vehicle)\s+at\s+(?P<zone>{ZONES})$",
    re.IGNORECASE,
)
_TRUCK_MODELS = {"f150", "silverado", "ram"}


def label_text_from(label: str, attrs: dict[str, str]) -> str:
    parts = [attrs.get("color"), attrs.get("make"), attrs.get("model")]
    words = [part for part in parts if part]
    if not words:
        return label.replace("_", " ").capitalize()
    titled = []
    for word in words:
        titled.append(word.capitalize() if word.islower() else word)
    return " ".join(titled)


def parse_line(text: str, zone_hint: str | None, ts_label: str) -> Observation:
    raw = " ".join(text.strip().split())
    activity_match = _ACTIVITY.search(raw)
    activities = [activity_match.group("activity").lower()] if activity_match else []
    activity_zone = activity_match.group("zone") if activity_match else None

    vehicle = _VEHICLE.match(raw)
    if vehicle:
        zone = vehicle.group("zone")
        attrs = {
            "color": vehicle.group("color").lower(),
            "make": vehicle.group("make"),
            "model": vehicle.group("model"),
        }
        if attrs["make"].islower():
            attrs["make"] = attrs["make"].capitalize()
        if attrs["model"].lower() in _TRUCK_MODELS:
            attrs["kind"] = "truck"
        detection = Detection(label="vehicle", attrs=attrs, zone=zone, confidence=1.0)
        caption = f"{label_text_from('vehicle', attrs)} spotted at {zone}, {ts_label}"
        return Observation(caption=caption, detections=[detection], activities=activities, scene_changed=True)

    unknown = _UNKNOWN.match(raw)
    if unknown:
        label = unknown.group("label").lower()
        zone = unknown.group("zone")
        attrs = {}
        if label in {"truck", "car"}:
            attrs["kind"] = label
            label = "vehicle"
        elif label == "vehicle":
            attrs["kind"] = "vehicle"
        detection = Detection(label=label, attrs=attrs, zone=zone, confidence=1.0)
        caption = f"Unknown {label_text_from(label, attrs)} spotted at {zone}, {ts_label}"
        return Observation(caption=caption, detections=[detection], activities=activities, scene_changed=True)

    simple = _SIMPLE.match(raw)
    if simple:
        label = simple.group("label").lower()
        zone = simple.group("zone")
        attrs: dict[str, str] = {}
        if label in {"truck", "car"}:
            attrs["kind"] = label
            label = "vehicle"
        detection = Detection(label=label, attrs=attrs, zone=zone, confidence=1.0)
        caption = f"{label_text_from(label, attrs)} spotted at {zone}, {ts_label}"
        return Observation(caption=caption, detections=[detection], activities=activities, scene_changed=True)

    if _EMPTY.match(raw) or raw == "":
        zone = zone_hint or (activity_zone or "")
        caption = f"No objects at {zone}, {ts_label}" if zone else f"Empty scene, {ts_label}"
        return Observation(caption=caption, detections=[], activities=activities, scene_changed=True)

    if activities:
        zone = activity_zone or zone_hint
        caption = f"{activities[0]} at {zone}, {ts_label}" if zone else f"{activities[0]}, {ts_label}"
        return Observation(caption=caption, detections=[], activities=activities, scene_changed=True)

    caption = f"{raw}, {ts_label}"
    return Observation(caption=caption, detections=[], activities=activities, scene_changed=True, confidence=0.3)


class TextScenePerceiver:
    """Turn a scripted line into an Observation. mode is reserved for a future LLM parser."""

    def __init__(self, mode: str = "regex") -> None:
        if mode not in {"regex", "llm"}:
            raise ValueError("TextScenePerceiver mode must be 'regex' or 'llm'")
        self.mode = mode

    async def perceive(
        self,
        frame: Frame,
        telemetry: Telemetry | None,
        scene_state: SceneState,
    ) -> Observation:
        del telemetry
        if self.mode != "regex":
            raise RuntimeError("LLM text parsing is disabled; use mode='regex' or the VLM perceiver")
        text = frame.text or ""
        obs = parse_line(text, frame.zone, frame.ts.strftime("%H:%M"))
        previous = scene_state.last_caption
        if previous is not None and previous == obs.caption:
            obs.scene_changed = False
        return obs
