"""Export zones (with check-in areas and cells) and a parity fixture for the web client.

The client re-implements the filter pipeline in TypeScript so replay works with no API.
The fixture lets a vitest check that both implementations agree on the same trace.

Run from the repo root:  apps/api/.venv/bin/python apps/web/scripts/export_content.py
"""

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

import h3  # noqa: E402
from shapely.geometry import mapping  # noqa: E402

from xplore.content import load_content  # noqa: E402
from xplore.geo.checkins import detect_checkins  # noqa: E402
from xplore.geo.filters import DEFAULT_MAX_ACCURACY_M  # noqa: E402
from xplore.geo.fix import EARTH_RADIUS_M, Fix  # noqa: E402
from xplore.geo.pipeline import DEFAULT_SMOOTH_WINDOW, accepted_fixes, filtered_cells, naive_cells  # noqa: E402

WEB = ROOT / "apps/web"


def rounded(geom: dict) -> dict:
    def r(x):  # type: ignore[no-untyped-def]
        return [r(v) for v in x] if isinstance(x, list | tuple) else round(x, 6)

    return {"type": geom["type"], "coordinates": r(geom["coordinates"])}


def fixture_trace() -> list[Fix]:
    """Deterministic walk east from the Clock Tower with a stop, a jump and a bad fix."""
    lat0, lon0, fixes, t = 30.3243, 78.0419, [], 1_765_870_200.0
    for i in range(12):  # 110 s stop at the tower
        fixes.append(Fix(t, lat0 + (i % 3) * 1e-5, lon0, 6.0))
        t += 10
    for i in range(150):
        east = i * 2.6
        lon = lon0 + math.degrees(east / (EARTH_RADIUS_M * math.cos(math.radians(lat0))))
        acc = 90.0 if i == 40 else 7.0
        lat = lat0 + (0.004 if i in (70, 71) else 0.0) + (i % 5 - 2) * 1e-5
        fixes.append(Fix(t, lat, lon, acc))
        t += 2
    return fixes


def main() -> None:
    c = load_content(ROOT / "data")
    zones = [
        {
            "slug": s,
            "name": z.name,
            "osm_id": z.osm_id,
            "geometry_kind": c.zone_kinds[s],
            "geometry": rounded(mapping(z.geom)),
            "checkin_area": rounded(mapping(c.checkin_areas[s])),
            "cells": sorted(h3.int_to_str(x) for x in c.zone_cells[s]),
        }
        for s, z in c.zones.items()
    ]
    content = {
        "attribution": "Zones © OpenStreetMap contributors, ODbL",
        "city": {"bbox": [77.97, 30.27, 78.10, 30.41], "cells": len(c.city_cells)},
        "pipeline": {
            "max_accuracy_m": DEFAULT_MAX_ACCURACY_M,
            "smooth_window": DEFAULT_SMOOTH_WINDOW,
        },
        "zones": zones,
        "quests": list(c.quests.values()),
    }
    (WEB / "public/content.json").write_text(json.dumps(content, separators=(",", ":")))

    fixes = fixture_trace()
    ok = accepted_fixes(fixes, "walk")
    fixture = {
        "fixes": [[f.t, f.lat, f.lon, f.accuracy_m] for f in fixes],
        "accepted_t": [f.t for f in ok],
        "filtered": sorted(h3.int_to_str(x) for x in filtered_cells(fixes, 10, "walk")),
        "naive": sorted(h3.int_to_str(x) for x in naive_cells(fixes, 10)),
        "checkins": {
            z["slug"]: [[k.start, k.end] for k in detect_checkins(ok, c.checkin_areas[z["slug"]])]
            for z in zones
        },
    }
    (WEB / "src/parity.fixture.json").write_text(json.dumps(fixture))
    print(f"{len(zones)} zones, fixture {len(fixes)} fixes -> {len(fixture['filtered'])} cells")


if __name__ == "__main__":
    main()
