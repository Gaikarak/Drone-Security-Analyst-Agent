"""Read-only tools. The agent is not allowed to write alerts."""

from datetime import datetime

from analyst.index.sql import Indexer


def search_frames(
    indexer: Indexer,
    run_id: str,
    query: str = "",
    t_from: datetime | None = None,
    t_to: datetime | None = None,
    label: str | None = None,
    zone: str | None = None,
    semantic: bool = True,
) -> list[dict]:
    frames = indexer.search_frames(run_id, query, t_from, t_to, label, zone, limit=30, semantic=semantic)
    return [
        {
            "frame_id": frame.frame_id,
            "ts": frame.ts.isoformat(timespec="seconds"),
            "zone": frame.zone,
            "caption": frame.caption,
            "labels": [item.label for item in frame.objects],
        }
        for frame in frames
    ]


def entity_timeline(indexer: Indexer, run_id: str, needle: str = "") -> list[dict]:
    needle_l = needle.lower()
    rows = []
    visits = indexer.list_visits(run_id)
    for entity in indexer.list_entities(run_id):
        blob = f"{entity.label_text} {entity.type} {entity.attrs}".lower()
        if needle_l and needle_l not in blob:
            continue
        own = [visit for visit in visits if visit.entity_id == entity.entity_id]
        rows.append(
            {
                "entity_id": entity.entity_id,
                "label_text": entity.label_text,
                "type": entity.type,
                "known": entity.known,
                "visit_count": entity.visit_count,
                "visits": [
                    {
                        "t_start": visit.t_start.isoformat(timespec="seconds"),
                        "t_end": visit.t_end.isoformat(timespec="seconds"),
                        "zone": visit.zone,
                        "frame_id": visit.frame_id,
                    }
                    for visit in own
                ],
            }
        )
    return rows


def list_alerts(indexer: Indexer, run_id: str) -> list[dict]:
    return [
        {
            "alert_id": alert.alert_id,
            "rule_id": alert.rule_id,
            "severity": alert.severity,
            "ts": alert.ts.isoformat(timespec="seconds"),
            "zone": alert.zone,
            "explanation": alert.explanation,
            "recommended_action": alert.recommended_action,
            "evidence_frame_ids": alert.evidence_frame_ids,
        }
        for alert in indexer.list_alerts(run_id)
    ]


def count_objects(indexer: Indexer, run_id: str) -> dict[str, int]:
    return indexer.count_objects(run_id)


def get_summary(indexer: Indexer, run_id: str, level: int = 3) -> str:
    summary = indexer.get_summary(run_id, level)
    return "" if summary is None else summary.text


def run_context(indexer: Indexer, run_id: str, max_frames: int = 60) -> dict:
    """Compact, read-only snapshot of a run for the LLM. Only processed frames, repeated captions dropped."""
    frames = sorted(indexer.search_frames(run_id, "", limit=2000, semantic=False), key=lambda f: f.ts)
    kept: list[dict] = []
    last_caption = None
    for frame in frames:
        if frame.gated or frame.caption == last_caption:
            continue
        last_caption = frame.caption
        kept.append(
            {
                "frame_id": frame.frame_id,
                "ts": frame.ts.isoformat(timespec="seconds"),
                "zone": frame.zone,
                "caption": frame.caption,
            }
        )
    return {
        "summary": get_summary(indexer, run_id, 3),
        "alerts": list_alerts(indexer, run_id),
        "entities": entity_timeline(indexer, run_id),
        "frames": kept[:max_frames],
        "frame_count": len(frames),
    }


def query_events(indexer: Indexer, run_id: str) -> dict:
    return {
        "visits": entity_timeline(indexer, run_id),
        "alerts": list_alerts(indexer, run_id),
    }
