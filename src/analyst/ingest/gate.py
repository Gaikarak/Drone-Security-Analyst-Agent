"""Skip unchanged frames. A heartbeat still processes one frame every N seconds."""

from datetime import datetime


def _token(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.hex()
    return " ".join(value.strip().lower().split())


def should_process(
    prev: bytes | str | None,
    curr: bytes | str,
    heartbeat_s: float,
    last_ts: datetime | None,
    ts: datetime,
) -> bool:
    if prev is None or last_ts is None:
        return True
    if _token(prev) != _token(curr):
        return True
    elapsed = (ts - last_ts).total_seconds()
    return elapsed >= heartbeat_s


class FrameGate:
    def __init__(self, heartbeat_s: float = 30.0) -> None:
        self.heartbeat_s = heartbeat_s
        self._prev: str | None = None
        self._last_ts: datetime | None = None

    def allow(self, token: bytes | str, ts: datetime) -> bool:
        decision = should_process(self._prev, token, self.heartbeat_s, self._last_ts, ts)
        if decision:
            self._prev = _token(token)
            self._last_ts = ts
        return decision


def plan_frames(
    samples: list[tuple[datetime, str]],
    heartbeat_s: float,
) -> list[dict[str, object]]:
    """Return one indexable record per sample, including gated frames."""
    gate = FrameGate(heartbeat_s)
    last_ref = 0
    records: list[dict[str, object]] = []
    for index, (ts, token) in enumerate(samples):
        process = gate.allow(token, ts)
        if process:
            last_ref = index
        records.append(
            {
                "index": index,
                "ts": ts,
                "process": process,
                "gated": not process,
                "observation_index": last_ref,
            }
        )
    return records
