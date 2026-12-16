import math
from dataclasses import dataclass, field
from typing import Any

import h3
import shapely
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry


@dataclass(frozen=True)
class Zone:
    slug: str
    name: str
    geom: BaseGeometry = field(compare=False)
    osm_id: str | None = None


def zone_from_feature(feature: dict[str, Any]) -> Zone:
    p = feature["properties"]
    return Zone(
        slug=p["slug"], name=p["name"], geom=shape(feature["geometry"]), osm_id=p.get("osm_id")
    )


def zone_cells(geom: BaseGeometry, res: int = 10) -> set[int]:
    """Cells whose centre lies in the polygon; a zone smaller than one cell gets the cell
    under its representative point, so every zone has at least one cell."""
    cells = {h3.str_to_int(c) for c in h3.geo_to_cells(geom, res)}
    if not cells:
        pt = geom.representative_point()
        cells = {h3.str_to_int(h3.latlng_to_cell(pt.y, pt.x, res))}
    return cells


def coverage(zone_cell_set: set[int], explored: set[int]) -> float:
    return len(zone_cell_set & explored) / len(zone_cell_set) if zone_cell_set else 0.0


# Check-ins use the zone grown by roughly one GPS error, so small zones (a single building,
# a tower) can be checked into at all. ponytail: one margin for every zone; per-zone if needed.
CHECKIN_MARGIN_M = 25.0


def buffer_m(geom: BaseGeometry, metres: float) -> BaseGeometry:
    """Buffer by metres via a local equirectangular projection (accurate at city scale)."""
    k = (111_320 * math.cos(math.radians(geom.centroid.y)), 110_574.0)
    in_m = shapely.transform(geom, lambda c: c * k)
    return shapely.transform(in_m.buffer(metres), lambda c: c / k)


def checkin_area(geom: BaseGeometry) -> BaseGeometry:
    return buffer_m(geom, CHECKIN_MARGIN_M)
