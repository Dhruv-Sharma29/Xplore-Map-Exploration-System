"""Fetch Xplore zones from OpenStreetMap via Overpass and write one GeoJSON per zone.

Run from the repo root:  apps/api/.venv/bin/python data/zones/fetch_zones.py

Every zone is a real OSM polygon, except the two road corridors, which are a fixed-width
buffer around real OSM road ways and are marked "geometry": "derived" in their properties.
Data © OpenStreetMap contributors, available under the ODbL.
"""

import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from shapely.geometry import LineString, MultiPolygon, Polygon, mapping
from shapely.ops import polygonize, unary_union

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/api"))
from xplore.geo.zones import buffer_m  # noqa: E402

OUT = Path(__file__).parent
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
CORRIDOR_HALF_WIDTH_M = 40

# slug: (name, OSM element, name note). Names are the OSM name unless noted.
POLYGONS = {
    "fri": ("Forest Research Institute", "way/527433578", None),
    "clock-tower": ("Ghanta Ghar (Clock Tower)", "way/1556686564", None),
    "parade-ground": ("Parade Ground", "way/104352315", None),
    "gandhi-park": ("Mahatma Gandhi Park", "way/104356534", None),
    "railway-station": ("Dehradun Railway Station", "way/177946851", None),
    "isbt": ("ISBT Dehradun", "way/451131123", None),
    "doon-university": ("Doon University", "way/334489110", None),
    "geu": ("Graphic Era (Deemed to be) University", "relation/20302011", None),
    "gehu": ("Graphic Era Hill University", "way/1120990358", None),
    "pacific-mall": ("Pacific Mall", "way/625327201", None),
    "sahastradhara-hill-park": ("Sahastradhara Hill Park", "way/1437083710", None),
    "santala-devi": ("Santala Devi", "way/333095595", None),
    "khalanga-park": ("Khalanga Park", "way/621566708", None),
    "buddha-park": ("Buddha Park", "way/621593171", None),
    "ram-leela-bazar": ("Ram Leela Bazar", "way/481204380", None),
    "mindrolling-shrine": ("Mindrolling (Shedra) College's Shrine", "way/1416315508", None),
    "malsi-zoo": (
        "Dehradun Zoo, Malsi",
        "way/1274650406",
        "OSM polygon is tourism=zoo with no name; name assigned by Xplore",
    ),
    "doon-school": ("The Doon School", "way/158385701", None),
}
# slug: (name, Overpass tag filter, bbox). In OSM the main Rajpur Road is named
# "Rajpur-Mussoorie Road"; the bbox stops it at Rajpur, before the climb to Mussoorie.
CORRIDORS = {
    "paltan-bazaar": (
        "Paltan Bazaar corridor",
        '"name"~"^Paltan Bazar"',
        "30.30,78.02,30.34,78.06",
    ),
    "rajpur-road": (
        "Rajpur Road corridor",
        '"name"~"^Rajpur(-Mussoorie)? Road$"',
        "30.320,78.035,30.390,78.075",
    ),
}


def overpass(query: str) -> dict:
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(8):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        req = urllib.request.Request(url, body, {"User-Agent": "xplore-v2-zone-fetch"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except Exception:
            if attempt == 7:
                raise
            time.sleep(5 * 2 ** (attempt // len(ENDPOINTS)))
    raise AssertionError


def element_polygon(el: dict) -> Polygon | MultiPolygon:
    if el["type"] == "way":
        return Polygon([(p["lon"], p["lat"]) for p in el["geometry"]])
    outers = [
        LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
        for m in el["members"]
        if m["type"] == "way" and m.get("role") == "outer"
    ]
    return unary_union(list(polygonize(unary_union(outers))))


def write(slug: str, geom, props: dict) -> None:
    feature = {"type": "Feature", "properties": {"slug": slug, **props}, "geometry": mapping(geom)}
    (OUT / f"{slug}.geojson").write_text(json.dumps(feature, indent=1) + "\n")


def main() -> None:
    fetched = datetime.now(UTC).date().isoformat()
    attribution = "© OpenStreetMap contributors, ODbL"
    ids = {"way": [], "relation": []}
    for _, el, _ in POLYGONS.values():
        kind, num = el.split("/")
        ids[kind].append(num)
    q = (
        f"[out:json][timeout:120];(way(id:{','.join(ids['way'])});"
        f"relation(id:{','.join(ids['relation'])}););out geom;"
    )
    by_id = {f"{e['type']}/{e['id']}": e for e in overpass(q)["elements"]}
    for slug, (name, el_id, note) in POLYGONS.items():
        el = by_id[el_id]
        props = {
            "name": name,
            "osm_id": el_id,
            "osm_name": el.get("tags", {}).get("name"),
            "geometry": "osm",
            "source": attribution,
            "fetched": fetched,
        }
        if note:
            props["note"] = note
        write(slug, element_polygon(el), props)

    for slug, (name, name_filter, bbox) in CORRIDORS.items():
        ways = overpass(f'[out:json][timeout:120];way["highway"][{name_filter}]({bbox});out geom;')[
            "elements"
        ]
        lines = unary_union(
            [LineString([(p["lon"], p["lat"]) for p in w["geometry"]]) for w in ways]
        )
        write(
            slug,
            buffer_m(lines, CORRIDOR_HALF_WIDTH_M),
            {
                "name": name,
                "osm_id": ",".join(f"way/{w['id']}" for w in ways),
                "geometry": "derived",
                "note": f"{CORRIDOR_HALF_WIDTH_M} m buffer around the listed OSM road ways",
                "source": attribution,
                "fetched": fetched,
            },
        )
    print(f"wrote {len(POLYGONS) + len(CORRIDORS)} zones")


if __name__ == "__main__":
    main()
