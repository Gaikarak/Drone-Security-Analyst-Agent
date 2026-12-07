"""Who is in each zone right now, and since when."""

from dataclasses import dataclass, field
from datetime import datetime

from analyst.models import Observation


@dataclass
class Presence:
    entity_id: str
    label: str
    zone: str
    since: datetime
    last_seen: datetime
    frame_ids: list[str] = field(default_factory=list)
    known: bool = False


@dataclass
class ActivityHit:
    name: str
    zone: str | None
    ts: datetime
    frame_id: str


class SceneState:
    def __init__(self, presence_ttl_s: float = 90.0) -> None:
        self.presence_ttl_s = presence_ttl_s
        self._present: dict[tuple[str, str], Presence] = {}
        self.activities: list[ActivityHit] = []
        self.last_caption: str | None = None

    def tick(self, ts: datetime) -> None:
        stale = []
        for key, presence in self._present.items():
            if (ts - presence.last_seen).total_seconds() > self.presence_ttl_s:
                stale.append(key)
        for key in stale:
            del self._present[key]

    def note_entity(
        self,
        entity_id: str,
        label: str,
        zone: str,
        ts: datetime,
        frame_id: str,
        known: bool,
    ) -> Presence:
        key = (entity_id, zone)
        current = self._present.get(key)
        if current is None or (ts - current.last_seen).total_seconds() > self.presence_ttl_s:
            current = Presence(
                entity_id=entity_id,
                label=label,
                zone=zone,
                since=ts,
                last_seen=ts,
                frame_ids=[frame_id],
                known=known,
            )
            self._present[key] = current
        else:
            current.last_seen = ts
            current.known = known
            if frame_id not in current.frame_ids:
                current.frame_ids.append(frame_id)
        return current

    def note_activity(self, name: str, zone: str | None, ts: datetime, frame_id: str) -> None:
        self.activities.append(ActivityHit(name=name, zone=zone, ts=ts, frame_id=frame_id))

    def apply_observation_meta(self, obs: Observation) -> None:
        self.last_caption = obs.caption

    def present(self, zone: str | None = None) -> list[Presence]:
        rows = list(self._present.values())
        if zone is None:
            return rows
        return [row for row in rows if row.zone == zone]

    def recent_activities(self, within_s: float, ts: datetime) -> list[ActivityHit]:
        return [
            hit
            for hit in self.activities
            if 0 <= (ts - hit.ts).total_seconds() <= within_s
        ]
