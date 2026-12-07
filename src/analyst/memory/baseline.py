"""Seeded hour-of-day histogram. Online learning is intentionally out of scope."""

from datetime import datetime


class Baseline:
    def __init__(self, table: dict) -> None:
        self.table = table or {}

    def is_anomalous(self, label: str, zone: str, ts: datetime) -> bool:
        zone_row = self.table.get(zone)
        if not zone_row:
            return False
        hours = zone_row.get(label)
        if hours is None:
            return False
        return ts.hour not in hours
