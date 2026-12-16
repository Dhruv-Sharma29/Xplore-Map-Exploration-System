from dataclasses import dataclass, field
from typing import Any

import h3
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
