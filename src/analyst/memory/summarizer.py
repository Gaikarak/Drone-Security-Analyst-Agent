"""Frame captions roll up to a minute, an hour, and one sentence for the run."""

from collections import defaultdict
from datetime import datetime

from analyst.models import Alert, Entity, FrameRecord, Sighting, Summary


def _minute(ts: datetime) -> datetime:
    return ts.replace(second=0, microsecond=0)


def _hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def build_summaries(
    run_id: str,
    frames: list[FrameRecord],
    alerts: list[Alert],
    entities: list[Entity],
    sightings: list[Sighting],
) -> list[Summary]:
    if not frames and not alerts:
        return []
    stamps = [frame.ts for frame in frames] or [alert.ts for alert in alerts]
    start = min(stamps)
    end = max(stamps)
    summaries: list[Summary] = []

    by_minute: dict[datetime, list[FrameRecord]] = defaultdict(list)
    for frame in frames:
        if frame.gated:
            continue
        by_minute[_minute(frame.ts)].append(frame)
    minute_texts: dict[datetime, str] = {}
    for index, minute in enumerate(sorted(by_minute)):
        captions = []
        for frame in by_minute[minute]:
            if frame.caption and frame.caption not in captions:
                captions.append(frame.caption)
        text = f"{minute.strftime('%H:%M')}: " + " | ".join(captions[:6])
        minute_texts[minute] = text
        summaries.append(
            Summary(
                id=f"{run_id}-m{index}",
                run_id=run_id,
                level=1,
                t_start=minute,
                t_end=minute,
                text=text,
            )
        )

    by_hour: dict[datetime, list[str]] = defaultdict(list)
    for minute, text in minute_texts.items():
        by_hour[_hour(minute)].append(text)
    for index, hour in enumerate(sorted(by_hour)):
        summaries.append(
            Summary(
                id=f"{run_id}-h{index}",
                run_id=run_id,
                level=2,
                t_start=hour,
                t_end=hour,
                text=" ".join(by_hour[hour][:8]),
            )
        )

    entity_bits = [
        f"{entity.label_text} ({entity.visit_count} visits)" for entity in entities
    ] or ["no tracked entities"]
    zones: list[str] = []
    for sighting in sightings:
        if sighting.zone not in zones:
            zones.append(sighting.zone)
    if alerts:
        alert_bits = [f"{alert.severity} alert {alert.rule_id}" for alert in alerts]
        alert_text = "; ".join(alert_bits)
    else:
        alert_text = "No alerts."
    zone_text = ", ".join(zones) if zones else "none"
    sentence = (
        f"Between {start.strftime('%H:%M:%S')} and {end.strftime('%H:%M:%S')}: "
        f"{', '.join(entity_bits)}. Zones: {zone_text}. {alert_text}"
    )
    summaries.append(
        Summary(id=f"{run_id}-d0", run_id=run_id, level=3, t_start=start, t_end=end, text=sentence)
    )
    return summaries
