"""SQLite is the source of exact answers. Qdrant reranks captions."""

import functools
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from analyst.index.vector import VectorStore, point_id
from analyst.models import Alert, Detection, Entity, FrameRecord, Sighting, Summary, Visit
from analyst.pipeline import RunResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    summary TEXT,
    stats_json TEXT
);
CREATE TABLE IF NOT EXISTS frames (
    frame_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    source TEXT,
    image_path TEXT,
    caption TEXT,
    objects_json TEXT,
    zone TEXT,
    scene_changed INTEGER,
    gated INTEGER,
    telemetry_id TEXT,
    vector_id INTEGER,
    observation_ref TEXT
);
CREATE TABLE IF NOT EXISTS telemetry (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    lat REAL, lon REAL, alt REAL, heading REAL,
    zone TEXT, battery REAL, dock_state TEXT, mission_id TEXT
);
CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    type TEXT, attrs_json TEXT, first_seen TEXT, last_seen TEXT,
    visit_count INTEGER, known INTEGER, label_text TEXT,
    PRIMARY KEY (run_id, entity_id)
);
CREATE TABLE IF NOT EXISTS sightings (
    id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    entity_id TEXT, frame_id TEXT, ts TEXT, zone TEXT, bbox_json TEXT, track_id TEXT,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS visits (
    id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    entity_id TEXT, zone TEXT, t_start TEXT, t_end TEXT, frame_id TEXT,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    seq INTEGER,
    payload TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    rule_id TEXT, severity TEXT, ts TEXT, entity_id TEXT, zone TEXT,
    explanation TEXT, recommended_action TEXT, evidence_json TEXT,
    dedupe_key TEXT, status TEXT,
    PRIMARY KEY (run_id, alert_id)
);
CREATE TABLE IF NOT EXISTS summaries (
    id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    level INTEGER, t_start TEXT, t_end TEXT, text TEXT,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


class Indexer:
    def __init__(self, db_path: str, vectors: VectorStore) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.vectors = vectors
        self._lock = threading.RLock()
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def persist(self, result: RunResult) -> None:
        level3 = next((item.text for item in result.summaries if item.level == 3), "")
        self.conn.execute("DELETE FROM runs WHERE run_id = ?", (result.run_id,))
        for table in ("frames", "telemetry", "entities", "sightings", "visits", "alerts", "summaries", "events"):
            self.conn.execute(f"DELETE FROM {table} WHERE run_id = ?", (result.run_id,))
        self.conn.execute(
            "INSERT INTO runs (run_id, scenario_id, summary, stats_json) VALUES (?, ?, ?, ?)",
            (result.run_id, result.scenario_id, level3, json.dumps(result.stats)),
        )
        for item in result.telemetry:
            self.conn.execute(
                """INSERT INTO telemetry
                (id, run_id, ts, lat, lon, alt, heading, zone, battery, dock_state, mission_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    item.id,
                    result.run_id,
                    _iso(item.ts),
                    item.lat,
                    item.lon,
                    item.alt,
                    item.heading,
                    item.zone,
                    item.battery,
                    item.dock_state,
                    item.mission_id,
                ),
            )
        entity_by_frame: dict[str, list[str]] = {}
        for sighting in result.sightings:
            ids = entity_by_frame.setdefault(sighting.frame_id, [])
            if sighting.entity_id not in ids:
                ids.append(sighting.entity_id)
        batch: list[tuple[str, str, dict]] = []
        for frame in result.frames:
            if frame.caption:
                batch.append((frame.frame_id, frame.caption, self._payload(frame, result.run_id, entity_by_frame)))
            self.conn.execute(
                """INSERT INTO frames
                (frame_id, run_id, ts, source, image_path, caption, objects_json, zone,
                 scene_changed, gated, telemetry_id, vector_id, observation_ref)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    frame.frame_id,
                    result.run_id,
                    _iso(frame.ts),
                    frame.source,
                    frame.image_path,
                    frame.caption,
                    json.dumps([det.model_dump() for det in frame.objects]),
                    frame.zone,
                    int(frame.scene_changed),
                    int(frame.gated),
                    frame.telemetry_id,
                    point_id(frame.frame_id) if frame.caption else None,
                    frame.observation_ref,
                ),
            )
        self.vectors.upsert_many(batch)
        for entity in result.entities:
            self.conn.execute(
                """INSERT INTO entities
                (entity_id, run_id, type, attrs_json, first_seen, last_seen, visit_count, known, label_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entity.entity_id,
                    result.run_id,
                    entity.type,
                    json.dumps(entity.attrs),
                    _iso(entity.first_seen),
                    _iso(entity.last_seen),
                    entity.visit_count,
                    int(entity.known),
                    entity.label_text,
                ),
            )
        for sighting in result.sightings:
            self.conn.execute(
                """INSERT INTO sightings
                (id, run_id, entity_id, frame_id, ts, zone, bbox_json, track_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sighting.id,
                    result.run_id,
                    sighting.entity_id,
                    sighting.frame_id,
                    _iso(sighting.ts),
                    sighting.zone,
                    json.dumps(sighting.bbox) if sighting.bbox else None,
                    sighting.track_id,
                ),
            )
        for visit in result.visits:
            self.conn.execute(
                """INSERT INTO visits (id, run_id, entity_id, zone, t_start, t_end, frame_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    visit.id,
                    result.run_id,
                    visit.entity_id,
                    visit.zone,
                    _iso(visit.t_start),
                    _iso(visit.t_end),
                    visit.frame_id,
                ),
            )
        for alert in result.alerts:
            self.conn.execute(
                """INSERT INTO alerts
                (alert_id, run_id, rule_id, severity, ts, entity_id, zone, explanation,
                 recommended_action, evidence_json, dedupe_key, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    alert.alert_id,
                    result.run_id,
                    alert.rule_id,
                    alert.severity,
                    _iso(alert.ts),
                    alert.entity_id,
                    alert.zone,
                    alert.explanation,
                    alert.recommended_action,
                    json.dumps(alert.evidence_frame_ids),
                    alert.dedupe_key,
                    alert.status,
                ),
            )
        for summary in result.summaries:
            self.conn.execute(
                """INSERT INTO summaries (id, run_id, level, t_start, t_end, text)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (summary.id, result.run_id, summary.level, _iso(summary.t_start), _iso(summary.t_end), summary.text),
            )
        for seq, event in enumerate(result.stream):
            self.conn.execute(
                "INSERT INTO events (run_id, seq, payload) VALUES (?, ?, ?)",
                (result.run_id, seq, json.dumps(event)),
            )
        self.conn.commit()

    @staticmethod
    def _payload(frame: FrameRecord, run_id: str, entity_by_frame: dict[str, list[str]]) -> dict:
        return {
            "run_id": run_id,
            "ts": _iso(frame.ts),
            "zone": frame.zone or "",
            "labels": [det.label for det in frame.objects],
            "entity_ids": entity_by_frame.get(frame.frame_id, []),
        }

    def rebuild_vectors(self) -> None:
        """Recreate vector points from SQLite, e.g. when the Qdrant folder is missing."""
        entity_by_frame: dict[str, dict[str, list[str]]] = {}
        for row in self.conn.execute("SELECT run_id, frame_id, entity_id FROM sightings"):
            ids = entity_by_frame.setdefault(row["run_id"], {}).setdefault(row["frame_id"], [])
            if row["entity_id"] not in ids:
                ids.append(row["entity_id"])
        rows = self.conn.execute("SELECT * FROM frames WHERE caption != ''").fetchall()
        batch = []
        for row in rows:
            frame = self._frame_from_row(row)
            lookup = entity_by_frame.get(row["run_id"], {})
            batch.append((frame.frame_id, frame.caption, self._payload(frame, row["run_id"], lookup)))
        self.vectors.upsert_many(batch)

    def ensure_vectors(self) -> None:
        if self.vectors.count() == 0:
            self.rebuild_vectors()

    def list_runs(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT run_id, scenario_id, summary, stats_json FROM runs ORDER BY run_id"
        ).fetchall()
        return [
            {
                "run_id": row["run_id"],
                "scenario_id": row["scenario_id"],
                "summary": row["summary"],
                "stats": json.loads(row["stats_json"] or "{}"),
            }
            for row in rows
        ]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "scenario_id": row["scenario_id"],
            "summary": row["summary"],
            "stats": json.loads(row["stats_json"] or "{}"),
        }

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else row["value"]

    def search_frames(
        self,
        run_id: str,
        q: str = "",
        t_from: datetime | None = None,
        t_to: datetime | None = None,
        label: str | None = None,
        zone: str | None = None,
        limit: int = 50,
        semantic: bool = True,
    ) -> list[FrameRecord]:
        """SQL filters first. Lexical hits are exact; vector hits only add similar captions."""
        rows = self._frame_rows(run_id)
        selected = [self._frame_from_row(row) for row in rows if _frame_matches(row, t_from, t_to, label, zone)]
        if not q.strip():
            return selected[:limit]
        tokens = query_tokens(q)
        scored: list[tuple[int, FrameRecord]] = []
        for frame in selected:
            blob = _frame_blob(frame)
            hits = sum(1 for token in tokens if token in blob or (len(token) > 3 and token.rstrip("s") in blob))
            if hits:
                scored.append((hits, frame))
        scored.sort(key=lambda pair: (-pair[0], pair[1].ts, pair[1].frame_id))
        merged = [frame for _, frame in scored]
        if semantic:
            seen = {frame.frame_id for frame in merged}
            by_id = {frame.frame_id: frame for frame in selected}
            for frame_id in self.vectors.search(q, run_id, zone=zone, limit=max(limit, 50)):
                if frame_id in by_id and frame_id not in seen:
                    seen.add(frame_id)
                    merged.append(by_id[frame_id])
        return merged[:limit]

    def list_entities(self, run_id: str) -> list[Entity]:
        rows = self.conn.execute(
            "SELECT * FROM entities WHERE run_id = ? ORDER BY entity_id",
            (run_id,),
        ).fetchall()
        return [
            Entity(
                entity_id=row["entity_id"],
                type=row["type"],
                attrs=json.loads(row["attrs_json"] or "{}"),
                first_seen=_parse(row["first_seen"]),
                last_seen=_parse(row["last_seen"]),
                visit_count=row["visit_count"],
                known=bool(row["known"]),
                label_text=row["label_text"],
            )
            for row in rows
        ]

    def list_visits(self, run_id: str) -> list[Visit]:
        rows = self.conn.execute(
            "SELECT * FROM visits WHERE run_id = ? ORDER BY t_start",
            (run_id,),
        ).fetchall()
        return [
            Visit(
                id=row["id"],
                entity_id=row["entity_id"],
                zone=row["zone"],
                t_start=_parse(row["t_start"]),
                t_end=_parse(row["t_end"]),
                frame_id=row["frame_id"],
            )
            for row in rows
        ]

    def list_telemetry(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM telemetry WHERE run_id = ? ORDER BY ts, id",
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_sightings(self, run_id: str) -> list[Sighting]:
        rows = self.conn.execute(
            "SELECT * FROM sightings WHERE run_id = ? ORDER BY ts",
            (run_id,),
        ).fetchall()
        return [
            Sighting(
                id=row["id"],
                entity_id=row["entity_id"],
                frame_id=row["frame_id"],
                ts=_parse(row["ts"]),
                zone=row["zone"],
                bbox=json.loads(row["bbox_json"]) if row["bbox_json"] else None,
                track_id=row["track_id"],
            )
            for row in rows
        ]

    def list_alerts(self, run_id: str) -> list[Alert]:
        rows = self.conn.execute(
            "SELECT * FROM alerts WHERE run_id = ? ORDER BY ts, alert_id",
            (run_id,),
        ).fetchall()
        return [
            Alert(
                alert_id=row["alert_id"],
                rule_id=row["rule_id"],
                severity=row["severity"],
                ts=_parse(row["ts"]),
                entity_id=row["entity_id"],
                zone=row["zone"],
                explanation=row["explanation"],
                recommended_action=row["recommended_action"],
                evidence_frame_ids=json.loads(row["evidence_json"] or "[]"),
                dedupe_key=row["dedupe_key"],
                status=row["status"],
                run_id=run_id,
            )
            for row in rows
        ]

    def get_summary(self, run_id: str, level: int = 3) -> Summary | None:
        row = self.conn.execute(
            "SELECT * FROM summaries WHERE run_id = ? AND level = ? ORDER BY t_start LIMIT 1",
            (run_id, level),
        ).fetchone()
        if row is None:
            return None
        return Summary(
            id=row["id"],
            run_id=run_id,
            level=row["level"],
            t_start=_parse(row["t_start"]),
            t_end=_parse(row["t_end"]),
            text=row["text"],
        )

    def count_objects(self, run_id: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for entity in self.list_entities(run_id):
            counts[entity.type] = counts.get(entity.type, 0) + 1
        return counts

    def stream_events(self, run_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT payload FROM events WHERE run_id = ? ORDER BY seq",
            (run_id,),
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def _frame_rows(self, run_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM frames WHERE run_id = ? ORDER BY ts, frame_id",
            (run_id,),
        ).fetchall()

    def _frame_from_row(self, row: sqlite3.Row) -> FrameRecord:
        objects = [Detection.model_validate(item) for item in json.loads(row["objects_json"] or "[]")]
        return FrameRecord(
            frame_id=row["frame_id"],
            run_id=row["run_id"],
            ts=_parse(row["ts"]),
            source=row["source"],
            image_path=row["image_path"],
            caption=row["caption"] or "",
            objects=objects,
            zone=row["zone"],
            scene_changed=bool(row["scene_changed"]),
            gated=bool(row["gated"]),
            observation_ref=row["observation_ref"],
            telemetry_id=row["telemetry_id"],
        )


def _locked(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


for _name, _fn in list(vars(Indexer).items()):
    if callable(_fn) and not _name.startswith("_") and not isinstance(_fn, staticmethod):
        setattr(Indexer, _name, _locked(_fn))


def _frame_matches(
    row: sqlite3.Row,
    t_from: datetime | None,
    t_to: datetime | None,
    label: str | None,
    zone: str | None,
) -> bool:
    ts = _parse(row["ts"])
    if t_from and ts < t_from:
        return False
    if t_to and ts > t_to:
        return False
    if zone and row["zone"] != zone:
        return False
    if label:
        objects = json.loads(row["objects_json"] or "[]")
        labels = {item.get("label") for item in objects}
        kinds = {item.get("attrs", {}).get("kind") for item in objects}
        if label not in labels and label not in kinds:
            return False
    return True


_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "there", "any", "did", "does", "do", "in", "on", "at",
    "of", "to", "me", "show", "find", "all", "video", "and", "or", "it", "this", "that", "with", "for",
}


def query_tokens(q: str) -> list[str]:
    words = "".join(ch.lower() if ch.isalnum() or ch == "_" else " " for ch in q).split()
    kept = [word for word in words if word not in _STOP and len(word) > 1]
    return kept or ([q.strip().lower()] if q.strip() else [])


def _frame_blob(frame: FrameRecord) -> str:
    parts = [frame.caption, frame.zone or ""]
    for item in frame.objects:
        parts.append(item.label)
        parts.extend(item.attrs.values())
    return " ".join(parts).lower()
