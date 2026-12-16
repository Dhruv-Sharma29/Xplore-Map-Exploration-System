"""Version-controlled content (zones, quests, study area) loaded from data/."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from xplore.geo.zones import Zone, checkin_area, zone_cells, zone_from_feature
from xplore.quests import validate

RES = 10


@dataclass
class Content:
    zones: dict[str, Zone]
    zone_kinds: dict[str, str]
    zone_cells: dict[str, set[int]]
    checkin_areas: dict[str, BaseGeometry]
    city_cells: set[int]
    quests: dict[str, dict[str, Any]]


def load_content(data_dir: Path) -> Content:
    zones, kinds = {}, {}
    for f in sorted((data_dir / "zones").glob("*.geojson")):
        feat = json.loads(f.read_text())
        z = zone_from_feature(feat)
        zones[z.slug] = z
        kinds[z.slug] = feat["properties"].get("geometry", "osm")
    city = shape(json.loads((data_dir / "city.geojson").read_text())["geometry"])
    quests = {}
    for f in sorted((data_dir / "quests").glob("*.yaml")):
        q = yaml.safe_load(f.read_text())
        validate(q, set(zones))
        quests[q["id"]] = q
    return Content(
        zones=zones,
        zone_kinds=kinds,
        zone_cells={s: zone_cells(z.geom, RES) for s, z in zones.items()},
        checkin_areas={s: checkin_area(z.geom) for s, z in zones.items()},
        city_cells=zone_cells(city, RES),
        quests=quests,
    )
