"""Point-in-polygon zone lookup. Coordinates are (lon, lat) in GeoJSON order."""

import json
from pathlib import Path

from shapely.geometry import Point, shape


class GeoZones:
    def __init__(self, named: list[tuple[str, object]], property_poly: object) -> None:
        self._named = named
        self._property = property_poly

    @classmethod
    def from_geojson(cls, path: Path) -> "GeoZones":
        doc = json.loads(path.read_text(encoding="utf-8"))
        named: list[tuple[str, object]] = []
        property_poly = None
        for feature in doc["features"]:
            poly = shape(feature["geometry"])
            name = feature["properties"]["name"]
            if name == "property":
                property_poly = poly
            else:
                named.append((name, poly))
        if property_poly is None:
            raise ValueError(f"{path} is missing a feature named 'property'")
        return cls(named, property_poly)

    def zone_at(self, lat: float, lon: float) -> str | None:
        point = Point(lon, lat)
        for name, poly in self._named:
            if poly.covers(point):
                return name
        if self._property.covers(point):
            return "property"
        return None

    def centroid(self, zone: str) -> tuple[float, float]:
        for name, poly in self._named:
            if name == zone:
                c = poly.centroid
                return (c.y, c.x)
        if zone == "property":
            c = self._property.centroid
            return (c.y, c.x)
        raise KeyError(zone)


def zone_at(lat: float, lon: float, zones: GeoZones) -> str | None:
    return zones.zone_at(lat, lon)
