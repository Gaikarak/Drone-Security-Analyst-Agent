"""Vision perceiver. A failed parse never becomes an alert, because detections stay empty."""

import json
import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from analyst.llm.openrouter import BudgetError, OfflineError, OpenRouterClient
from analyst.memory.working import SceneState
from analyst.models import Detection, Frame, Observation, Telemetry

log = logging.getLogger(__name__)

VEHICLE_WORDS = {"vehicle", "car", "truck", "van", "suv", "pickup", "sedan", "bus", "motorcycle"}
PERSON_WORDS = {"person", "people", "man", "woman", "pedestrian", "human"}

OBSERVATION_SCHEMA = {
    "type": "object",
    "properties": {
        "caption": {"type": "string"},
        "detections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "color": {"type": "string"},
                    "make": {"type": "string"},
                    "model": {"type": "string"},
                },
                "required": ["label", "color", "make", "model"],
                "additionalProperties": False,
            },
        },
        "activities": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["caption", "detections", "activities"],
    "additionalProperties": False,
}

PROMPT = (
    "Describe this security-camera frame. Reply with JSON only. "
    "caption: one sentence. detections: each person or vehicle with label, color, make, model "
    "(empty string when unknown; never guess a make). activities: list any of these that you can see "
    "happening, otherwise leave it empty: 'smoke', 'fire', 'flames', "
    "'climbing' (someone climbing or scaling a wall, fence or gate), "
    "'forced_entry' (someone prying, cutting or breaking a door, window, lock or gate). "
    "You do not decide alerts."
)

# The rule engine only ever sees this closed vocabulary; free text from a model never reaches it.
KNOWN_ACTIVITIES = {"smoke", "fire", "flames", "climbing", "forced_entry"}
ACTIVITY_ALIASES = {
    "climb": "climbing", "climbs": "climbing", "scaling": "climbing", "scale": "climbing",
    "scaling_wall": "climbing", "climbing_fence": "climbing", "climbing_wall": "climbing",
    "prying": "forced_entry", "pry": "forced_entry", "breaking_in": "forced_entry",
    "break_in": "forced_entry", "forcing": "forced_entry", "cutting": "forced_entry",
    "forced_entry_attempt": "forced_entry", "tampering": "forced_entry",
}


def normalise_activity(name: str) -> str | None:
    key = "_".join(name.strip().lower().replace("-", " ").split())
    key = ACTIVITY_ALIASES.get(key, key)
    return key if key in KNOWN_ACTIVITIES else None


class VlmDetection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str
    color: str = ""
    make: str = ""
    model: str = ""


class VlmObservation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    caption: str = Field(min_length=1)
    detections: list[VlmDetection] = Field(default_factory=list)
    activities: list[str] = Field(default_factory=list)


def validate_payload(payload: dict) -> VlmObservation:
    return VlmObservation.model_validate(payload)


def to_observation(parsed: VlmObservation) -> Observation:
    detections: list[Detection] = []
    for item in parsed.detections:
        word = item.label.strip().lower()
        if word in PERSON_WORDS:
            label, attrs = "person", {}
        elif word in VEHICLE_WORDS:
            label = "vehicle"
            attrs = {"kind": word} if word != "vehicle" else {}
        else:
            continue
        for key, value in (("color", item.color), ("make", item.make), ("model", item.model)):
            if value.strip():
                attrs[key] = value.strip()
        detections.append(Detection(label=label, attrs=attrs, confidence=0.6))
    activities = list(dict.fromkeys(a for a in map(normalise_activity, parsed.activities) if a))
    return Observation(
        caption=parsed.caption.strip(),
        detections=detections,
        activities=activities,
        scene_changed=True,
        confidence=0.6,
    )


def low_confidence(reason: str) -> Observation:
    """Stored caption only: no detections, so no entity and no alert can come from it."""
    return Observation(
        caption=f"Unparsed vision response ({reason})",
        detections=[],
        activities=[],
        scene_changed=False,
        confidence=0.2,
    )


class VlmPerceiver:
    def __init__(self, client: OpenRouterClient) -> None:
        self.client = client

    async def perceive(
        self,
        frame: Frame,
        telemetry: Telemetry | None,
        scene_state: SceneState,
    ) -> Observation:
        del telemetry
        image = _read_image(frame)
        prompt = f"{PROMPT} Previous caption: {scene_state.last_caption or 'none'}."
        try:
            payload = self.client.complete_json(prompt, OBSERVATION_SCHEMA, image, validator=validate_payload)
            return to_observation(validate_payload(payload))
        except (OfflineError, BudgetError) as exc:
            return low_confidence(type(exc).__name__)
        except (RuntimeError, ValueError) as exc:
            log.warning("vision frame %s unparsed: %s", frame.frame_id, exc)
            return low_confidence("parse failed")


class RoutingPerceiver:
    """Text frames use the regex parser; image frames use the VLM. Only for local live runs."""

    def __init__(self, text, vision) -> None:
        self.text = text
        self.vision = vision

    async def perceive(self, frame, telemetry, scene_state):
        if frame.image_path:
            return await self.vision.perceive(frame, telemetry, scene_state)
        return await self.text.perceive(frame, telemetry, scene_state)


def load_clip_observations(path: Path) -> list[dict]:
    document = json.loads(path.read_text(encoding="utf-8"))
    return list(document.get("captions", []))


def _read_image(frame: Frame) -> bytes | None:
    if not frame.image_path:
        return None
    path = Path(frame.image_path)
    return path.read_bytes() if path.is_file() else None
