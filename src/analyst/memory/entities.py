"""Resolve detections to stable entities and contiguous visits."""

from datetime import datetime

from analyst.models import Detection, Entity, Sighting, Visit
from analyst.perception.text_scene import label_text_from


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


class EntityResolver:
    def __init__(self, known_entities: list[dict], visit_gap_s: float = 1800.0) -> None:
        self.known_entities = known_entities
        self.visit_gap_s = visit_gap_s
        self.entities: list[Entity] = []
        self.sightings: list[Sighting] = []
        self.visits: list[Visit] = []
        self._open: dict[str, Visit] = {}
        self._claimed: dict[str, set[str]] = {}
        self._entity_seq = 0
        self._sight_seq = 0
        self._visit_seq = 0

    def resolve(
        self, detection: Detection, ts: datetime, zone: str, frame_id: str, peers: int = 1
    ) -> Entity:
        """peers = how many detections of this label the same frame holds; one entity can only be one of them."""
        zone_name = detection.zone or zone
        claimed = self._claimed.setdefault(frame_id, set())
        entity = self._match(detection, ts, claimed, peers)
        if entity is None:
            entity = self._create(detection, ts)
            self._open_visit(entity, zone_name, ts, frame_id)
        else:
            self._touch(entity, detection, ts, zone_name, frame_id)
        claimed.add(entity.entity_id)
        self._sight_seq += 1
        self.sightings.append(
            Sighting(
                id=f"s{self._sight_seq}",
                entity_id=entity.entity_id,
                frame_id=frame_id,
                ts=ts,
                zone=zone_name,
                bbox=detection.bbox,
                track_id=detection.track_hint,
            )
        )
        return entity

    def sightings_for(self, entity_id: str) -> list[Sighting]:
        return [row for row in self.sightings if row.entity_id == entity_id]

    def _match(self, detection: Detection, ts: datetime, claimed: set[str], peers: int = 1) -> Entity | None:
        plate = _norm(detection.attrs.get("plate"))
        if plate:
            for entity in self.entities:
                if entity.type == detection.label and _norm(entity.attrs.get("plate")) == plate:
                    return entity
        if detection.label == "person" and not _meaningful_attrs(detection):
            recent = [
                entity
                for entity in self.entities
                if entity.type == "person"
                and entity.entity_id not in claimed
                and not _meaningful_entity_attrs(entity)
                and (ts - entity.last_seen).total_seconds() <= self.visit_gap_s
            ]
            # With several people in one frame and nothing to tell them apart, take them in order.
            if len(recent) == 1 or (peers > 1 and recent):
                return recent[0]
            return None
        for entity in self.entities:
            if entity.entity_id in claimed:
                continue
            if entity.type == detection.label and _attrs_compatible(detection, entity):
                return entity
        return None

    def _create(self, detection: Detection, ts: datetime) -> Entity:
        self._entity_seq += 1
        attrs = {key: value for key, value in detection.attrs.items() if value}
        entity = Entity(
            entity_id=f"e{self._entity_seq}",
            type=detection.label,
            attrs=attrs,
            first_seen=ts,
            last_seen=ts,
            visit_count=1,
            known=self._is_known(detection),
            label_text=label_text_from(detection.label, attrs),
        )
        self.entities.append(entity)
        return entity

    def _touch(
        self,
        entity: Entity,
        detection: Detection,
        ts: datetime,
        zone: str,
        frame_id: str,
    ) -> None:
        for key, value in detection.attrs.items():
            if value and key not in entity.attrs:
                entity.attrs[key] = value
        entity.label_text = label_text_from(entity.type, entity.attrs)
        if self._is_known(detection):
            entity.known = True
        gap = (ts - entity.last_seen).total_seconds()
        if gap > self.visit_gap_s:
            self._close(entity)
            entity.visit_count += 1
            self._open_visit(entity, zone, ts, frame_id)
        else:
            visit = self._open.get(entity.entity_id)
            if visit is None:
                self._open_visit(entity, zone, ts, frame_id)
            else:
                visit.t_end = ts
        entity.last_seen = ts

    def _open_visit(self, entity: Entity, zone: str, ts: datetime, frame_id: str) -> None:
        self._visit_seq += 1
        visit = Visit(
            id=f"v{self._visit_seq}",
            entity_id=entity.entity_id,
            zone=zone,
            t_start=ts,
            t_end=ts,
            frame_id=frame_id,
        )
        self.visits.append(visit)
        self._open[entity.entity_id] = visit

    def _close(self, entity: Entity) -> None:
        self._open.pop(entity.entity_id, None)

    def _is_known(self, detection: Detection) -> bool:
        plate = _norm(detection.attrs.get("plate"))
        for known in self.known_entities:
            if known.get("type") != detection.label:
                continue
            known_plate = _norm(known.get("plate"))
            if plate and known_plate and plate == known_plate:
                return True
            make_ok = _norm(known.get("make")) == _norm(detection.attrs.get("make"))
            model_ok = _norm(known.get("model")) == _norm(detection.attrs.get("model"))
            if not (_norm(known.get("make")) and _norm(known.get("model")) and make_ok and model_ok):
                continue
            known_color = _norm(known.get("color"))
            if known_color and known_color != _norm(detection.attrs.get("color")):
                continue
            return True
        return False


def _meaningful_attrs(detection: Detection) -> bool:
    return any(detection.attrs.get(key) for key in ("color", "make", "model", "plate"))


def _meaningful_entity_attrs(entity: Entity) -> bool:
    return any(entity.attrs.get(key) for key in ("color", "make", "model", "plate"))


def _colours_overlap(left: str | None, right: str | None) -> bool:
    """'dark red' and 'red' are the same car under different light; 'black' and 'red' are not."""
    a, b = set(_norm(left).split()), set(_norm(right).split())
    return not a or not b or bool(a & b)


def _attrs_compatible(detection: Detection, entity: Entity) -> bool:
    """Vehicles merge only when make agrees and color/model do not contradict, unless plates match."""
    det_plate = _norm(detection.attrs.get("plate"))
    ent_plate = _norm(entity.attrs.get("plate"))
    if det_plate and ent_plate:
        return det_plate == ent_plate
    det_make = _norm(detection.attrs.get("make"))
    ent_make = _norm(entity.attrs.get("make"))
    if not det_make and not ent_make:
        # A vision model that never guesses a make: fall back to model and colour words.
        left_model = _norm(detection.attrs.get("model"))
        right_model = _norm(entity.attrs.get("model"))
        if left_model and right_model and left_model != right_model:
            return False
        return _colours_overlap(detection.attrs.get("color"), entity.attrs.get("color"))
    if not det_make or not ent_make or det_make != ent_make:
        return False
    for key in ("model", "color"):
        left = _norm(detection.attrs.get(key))
        right = _norm(entity.attrs.get(key))
        if left and right and left != right:
            return False
    return True
