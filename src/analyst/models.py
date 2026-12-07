"""Pydantic domain models. Scenario time is naive local time; never wall-clock."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Detection(BaseModel):
    label: str
    attrs: dict[str, str] = Field(default_factory=dict)
    zone: str | None = None
    bbox: list[float] | None = None
    confidence: float = 1.0
    track_hint: str | None = None


class Observation(BaseModel):
    caption: str
    detections: list[Detection] = Field(default_factory=list)
    activities: list[str] = Field(default_factory=list)
    scene_changed: bool = True
    confidence: float = 1.0


class Frame(BaseModel):
    frame_id: str
    ts: datetime
    source: Literal["text", "video"] = "text"
    text: str | None = None
    image_path: str | None = None
    zone: str | None = None
    run_id: str | None = None


class Telemetry(BaseModel):
    id: str
    ts: datetime
    lat: float
    lon: float
    alt: float
    heading: float
    zone: str | None = None
    battery: float
    dock_state: str
    mission_id: str
    run_id: str | None = None


class FrameRecord(BaseModel):
    frame_id: str
    run_id: str
    ts: datetime
    source: str
    image_path: str | None = None
    caption: str
    objects: list[Detection] = Field(default_factory=list)
    zone: str | None = None
    scene_changed: bool = True
    gated: bool = False
    observation_ref: str | None = None
    telemetry_id: str | None = None


class Sighting(BaseModel):
    id: str
    entity_id: str
    frame_id: str
    ts: datetime
    zone: str
    bbox: list[float] | None = None
    track_id: str | None = None


class Visit(BaseModel):
    id: str
    entity_id: str
    zone: str
    t_start: datetime
    t_end: datetime
    frame_id: str


class Entity(BaseModel):
    entity_id: str
    type: str
    attrs: dict[str, str] = Field(default_factory=dict)
    first_seen: datetime
    last_seen: datetime
    visit_count: int = 1
    known: bool = False
    label_text: str


class Alert(BaseModel):
    alert_id: str
    rule_id: str
    severity: str
    ts: datetime
    entity_id: str | None = None
    zone: str | None = None
    explanation: str
    recommended_action: str
    evidence_frame_ids: list[str] = Field(default_factory=list)
    dedupe_key: str
    status: str = "open"
    run_id: str | None = None


class AlertDraft(BaseModel):
    rule_id: str
    severity: str
    ts: datetime
    entity_id: str | None = None
    zone: str | None = None
    explanation: str
    recommended_action: str
    evidence_frame_ids: list[str] = Field(default_factory=list)
    dedupe_key: str


class Summary(BaseModel):
    id: str
    run_id: str
    level: int
    t_start: datetime
    t_end: datetime
    text: str


class Answer(BaseModel):
    question: str
    answer: str
    frame_ids: list[str] = Field(default_factory=list)
    tool_trace: list[str] = Field(default_factory=list)
