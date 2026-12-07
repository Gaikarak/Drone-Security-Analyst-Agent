"""Load property, rules, allowlist, and zone geometry from config/."""

from pathlib import Path
from typing import Any

import yaml

from analyst.ingest.zones import GeoZones

ROOT = Path(__file__).resolve().parents[2]


def _read_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


class AppConfig:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or ROOT
        cfg = self.root / "config"
        self.property: dict[str, Any] = _read_yaml(cfg / "property.yaml")
        rules_doc = _read_yaml(cfg / "rules.yaml")
        self.rules: list[dict[str, Any]] = list(rules_doc.get("rules", []))
        known_doc = _read_yaml(cfg / "known_entities.yaml")
        self.known_entities: list[dict[str, Any]] = list(known_doc.get("entities", []))
        self.zones = GeoZones.from_geojson(cfg / "zones.geojson")
        self.scenarios_dir = self.root / "scenarios"

    def scenario_path(self, scenario_id: str) -> Path:
        path = self.scenarios_dir / f"{scenario_id}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Unknown scenario: {scenario_id}")
        return path
