"""Turn a hand-drawn route into a truth file for a REAL recording.

1. Record a walk or ride as GPX (see docs/TODO-OWNER.md) and save it as
   data/traces/{tuning|heldout}/<name>.gpx  (no "synthetic_" prefix).
2. Open the GPX on https://geojson.io, draw the route you actually took as one line, and save
   it as GeoJSON.
3. Run, from the repo root:
   apps/api/.venv/bin/python eval/make_truth.py data/traces/heldout/<name>.gpx route.geojson \\
       --mode walk --visits clock-tower,paltan-bazaar
   --visits lists the zones where you really stopped for 60 s or more.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gpx", type=Path)
    ap.add_argument("route", type=Path, help="GeoJSON with one LineString (lon, lat)")
    ap.add_argument("--mode", choices=["walk", "ride"], required=True)
    ap.add_argument("--visits", default="", help="comma-separated zone slugs")
    a = ap.parse_args()
    if a.gpx.name.startswith("synthetic_"):
        sys.exit("Real traces must not use the synthetic_ prefix")
    gj = json.loads(a.route.read_text())
    geom = (
        gj["features"][0]["geometry"]
        if gj.get("type") == "FeatureCollection"
        else gj.get("geometry", gj)
    )
    if geom["type"] != "LineString":
        sys.exit("Draw the route as a single line")
    zones = {p.stem for p in (ROOT / "data/zones").glob("*.geojson")}
    visits = [v for v in a.visits.split(",") if v]
    unknown = sorted(set(visits) - zones)
    if unknown:
        sys.exit(f"Unknown zone slug(s): {unknown}")
    truth = {
        "synthetic": False,
        "mode": a.mode,
        "visits": visits,
        "route": [[round(lat, 7), round(lon, 7)] for lon, lat, *_ in geom["coordinates"]],
    }
    out = a.gpx.with_suffix(".truth.json")
    out.write_text(json.dumps(truth) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
