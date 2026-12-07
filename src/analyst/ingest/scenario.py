"""Load a scenario YAML file and expand it into ordered frame and telemetry events."""

import re
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from analyst.ingest.zones import GeoZones
from analyst.models import Frame, Telemetry


class FrameSpec(BaseModel):
    t: str
    text: str | None = None
    zone: str | None = None
    image: str | None = None
    repeat: int = 1
    step_s: float = 1.0


class TelemetryWindow(BaseModel):
    t_start: str
    t_end: str
    zone: str | None = None
    lat: float | None = None
    lon: float | None = None
    alt: float | None = None
    battery: float | None = None
    heading: float | None = None
    dock_state: str | None = None


class TelemetrySample(BaseModel):
    t: str
    zone: str | None = None
    lat: float | None = None
    lon: float | None = None
    alt: float | None = None
    battery: float | None = None
    heading: float | None = None
    dock_state: str | None = None
    outside: bool = False


class TelemetrySpec(BaseModel):
    interval_s: float = 1.0
    alt: float = 40.0
    heading: float = 180.0
    battery: float = 80.0
    dock_state: str = "in_flight"
    mission_id: str = "mission-1"
    windows: list[TelemetryWindow] = Field(default_factory=list)
    samples: list[TelemetrySample] = Field(default_factory=list)


class Scenario(BaseModel):
    id: str
    name: str
    day: str
    frames: list[FrameSpec] = Field(default_factory=list)
    telemetry: TelemetrySpec = Field(default_factory=TelemetrySpec)
    expected: dict[str, Any] = Field(default_factory=dict)


def load_scenario(path: Path) -> Scenario:
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return Scenario.model_validate(raw)


def _stamp(day: str, clock: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}")


_ZONE_IN_TEXT = re.compile(
    r"(?:at|empty)\s+(main_gate|garage|perimeter_fence|warehouse|dock|property)\b",
    re.IGNORECASE,
)


def _zone_from_text(text: str | None, explicit: str | None) -> str | None:
    if explicit:
        return explicit
    if not text:
        return None
    match = _ZONE_IN_TEXT.search(text)
    return match.group(1) if match else None


def iter_frames(scenario: Scenario) -> Iterator[Frame]:
    seq = 0
    for spec in scenario.frames:
        start = _stamp(scenario.day, spec.t)
        count = max(spec.repeat, 1)
        for i in range(count):
            seq += 1
            yield Frame(
                frame_id=f"{scenario.id}-{seq:04d}",
                ts=start + timedelta(seconds=spec.step_s * i),
                source="video" if spec.image else "text",
                text=spec.text,
                image_path=spec.image,
                zone=_zone_from_text(spec.text, spec.zone),
            )


def _position(
    zones: GeoZones,
    zone: str | None,
    lat: float | None,
    lon: float | None,
    outside: bool,
) -> tuple[float, float, str | None]:
    if outside:
        return (lat if lat is not None else 500.0, lon if lon is not None else 500.0, None)
    if lat is not None and lon is not None:
        resolved = zones.zone_at(lat, lon) if zone is None else zone
        return (lat, lon, resolved)
    if zone:
        clat, clon = zones.centroid(zone)
        return (clat, clon, zone)
    clat, clon = zones.centroid("dock")
    return (clat, clon, "dock")


def iter_telemetry(scenario: Scenario, zones: GeoZones) -> Iterator[Telemetry]:
    spec = scenario.telemetry
    seq = 0
    step = timedelta(seconds=spec.interval_s)

    def emit(
        ts: datetime,
        zone: str | None,
        lat: float | None,
        lon: float | None,
        alt: float | None,
        battery: float | None,
        heading: float | None,
        dock_state: str | None,
        outside: bool = False,
    ) -> Telemetry:
        nonlocal seq
        seq += 1
        rlat, rlon, rzone = _position(zones, zone, lat, lon, outside)
        return Telemetry(
            id=f"{scenario.id}-tel-{seq:04d}",
            ts=ts,
            lat=rlat,
            lon=rlon,
            alt=spec.alt if alt is None else alt,
            heading=spec.heading if heading is None else heading,
            zone=rzone,
            battery=spec.battery if battery is None else battery,
            dock_state=spec.dock_state if dock_state is None else dock_state,
            mission_id=spec.mission_id,
        )

    for window in spec.windows:
        cursor = _stamp(scenario.day, window.t_start)
        end = _stamp(scenario.day, window.t_end)
        while cursor <= end:
            yield emit(
                cursor,
                window.zone,
                window.lat,
                window.lon,
                window.alt,
                window.battery,
                window.heading,
                window.dock_state,
            )
            cursor += step
    for sample in spec.samples:
        yield emit(
            _stamp(scenario.day, sample.t),
            sample.zone,
            sample.lat,
            sample.lon,
            sample.alt,
            sample.battery,
            sample.heading,
            sample.dock_state,
            outside=sample.outside,
        )


def iter_events(scenario: Scenario, zones: GeoZones) -> Iterator[Frame | Telemetry]:
    """Merge frames and telemetry. Telemetry at a shared timestamp is yielded first."""
    frames = list(iter_frames(scenario))
    telemetry = list(iter_telemetry(scenario, zones))
    combined: list[tuple[datetime, int, Frame | Telemetry]] = []
    combined.extend((item.ts, 0, item) for item in telemetry)
    combined.extend((item.ts, 1, item) for item in frames)
    combined.sort(key=lambda row: (row[0], row[1], _event_id(row[2])))
    for _, _, event in combined:
        yield event


def _event_id(event: Frame | Telemetry) -> str:
    if isinstance(event, Frame):
        return event.frame_id
    return event.id
