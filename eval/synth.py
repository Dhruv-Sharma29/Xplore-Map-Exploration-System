"""Generate SYNTHETIC GPS traces along real OSM streets in Dehradun.

Routes are shortest paths on the OSM road network between real zones. The GPS noise
(jitter, jumps, dropouts) is simulated. Nothing here is a real recording: every file
written is named synthetic_* and its truth sidecar says "synthetic": true.

Run from the repo root:  apps/api/.venv/bin/python eval/synth.py
"""

import heapq
import json
import math
import random
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from shapely.geometry import Point, shape  # noqa: E402

from xplore.geo.fix import EARTH_RADIUS_M, Fix, haversine_m  # noqa: E402
from xplore.geo.gpx import to_gpx  # noqa: E402

NETWORK_CACHE = ROOT / "eval/.cache/network.json"  # gitignored; re-fetched if missing
BBOX = "30.25,77.95,30.42,78.12"
NO_RIDE = {
    "footway",
    "path",
    "steps",
    "pedestrian",
    "cycleway",
    "bridleway",
    "corridor",
}
SKIP = {"proposed", "construction", "platform", "elevator", "bus_stop", "raceway"}


@dataclass
class Noise:
    sigma_m: float = 8.0  # per-axis Gaussian jitter
    jump_rate: float = 0.01  # probability a fix starts a jump burst
    jump_m: tuple[float, float] = (150.0, 600.0)
    confident_jump_frac: float = (
        0.5  # jumps that still report good accuracy (hard case)
    )
    drop_rate: float = 0.004  # probability a fix starts a dropout
    drop_s: tuple[float, float] = (20.0, 120.0)


@dataclass
class Scenario:
    name: str
    split: str  # tuning | heldout
    mode: str  # walk | ride
    start: str  # zone slug
    end: str
    stops: dict[str, float]  # zone slug -> stop seconds at that end of the route
    seed: int


SCENARIOS = [
    Scenario(
        "walk_clocktower_paltan",
        "tuning",
        "walk",
        "clock-tower",
        "paltan-bazaar",
        {"paltan-bazaar": 180},
        1,
    ),
    Scenario(
        "walk_gandhipark_paradeground",
        "tuning",
        "walk",
        "gandhi-park",
        "parade-ground",
        {"gandhi-park": 150, "parade-ground": 150},
        2,
    ),
    Scenario("ride_railway_isbt", "tuning", "ride", "railway-station", "isbt", {}, 3),
    Scenario(
        "walk_fri_doonschool", "tuning", "walk", "fri", "doon-school", {"fri": 240}, 4
    ),
    Scenario(
        "ride_clocktower_pacificmall",
        "tuning",
        "ride",
        "clock-tower",
        "pacific-mall",
        {"pacific-mall": 300},
        5,
    ),
    Scenario("walk_geu_gehu", "tuning", "walk", "geu", "gehu", {"gehu": 120}, 6),
    Scenario("ride_isbt_clocktower", "heldout", "ride", "isbt", "clock-tower", {}, 11),
    Scenario(
        "walk_paradeground_clocktower",
        "heldout",
        "walk",
        "parade-ground",
        "clock-tower",
        {"clock-tower": 120},
        12,
    ),
    Scenario(
        "ride_pacificmall_sahastradhara",
        "heldout",
        "ride",
        "pacific-mall",
        "sahastradhara-hill-park",
        {"sahastradhara-hill-park": 300},
        13,
    ),
    Scenario(
        "walk_railway_paltan",
        "heldout",
        "walk",
        "railway-station",
        "paltan-bazaar",
        {"railway-station": 90, "paltan-bazaar": 200},
        14,
    ),
]


def load_zones() -> dict[str, dict]:
    zones = {}
    for f in sorted((ROOT / "data/zones").glob("*.geojson")):
        feat = json.loads(f.read_text())
        zones[feat["properties"]["slug"]] = feat
    return zones


def fetch_network() -> dict:
    if NETWORK_CACHE.exists():
        return json.loads(NETWORK_CACHE.read_text())
    q = f'[out:json][timeout:300];way["highway"]({BBOX});out geom;'
    body = urllib.parse.urlencode({"data": q}).encode()
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]
    for attempt in range(10):
        req = urllib.request.Request(
            endpoints[attempt % 2], body, {"User-Agent": "xplore-v2-eval"}
        )
        try:
            with urllib.request.urlopen(req, timeout=400) as r:
                data = json.load(r)
            break
        except Exception:
            if attempt == 9:
                raise
            time.sleep(15 * (attempt + 1))
    NETWORK_CACHE.parent.mkdir(parents=True, exist_ok=True)
    NETWORK_CACHE.write_text(json.dumps(data))
    return data


class Graph:
    def __init__(self, osm: dict, mode: str):
        self.coord: dict[int, tuple[float, float]] = {}
        self.adj: dict[int, list[tuple[int, float]]] = {}
        for w in osm["elements"]:
            hw = w.get("tags", {}).get("highway", "")
            if hw in SKIP or (mode == "ride" and hw in NO_RIDE):
                continue
            pts = list(zip(w["nodes"], w["geometry"], strict=True))
            for (a, ga), (b, gb) in zip(pts, pts[1:], strict=False):
                self.coord[a] = (ga["lat"], ga["lon"])
                self.coord[b] = (gb["lat"], gb["lon"])
                d = haversine_m(ga["lat"], ga["lon"], gb["lat"], gb["lon"])
                self.adj.setdefault(a, []).append((b, d))
                self.adj.setdefault(b, []).append((a, d))
        # keep the largest connected component so every pair of zones has a path
        seen: set[int] = set()
        best: set[int] = set()
        for start in self.adj:
            if start in seen:
                continue
            comp, stack = {start}, [start]
            while stack:
                for m, _ in self.adj[stack.pop()]:
                    if m not in comp:
                        comp.add(m)
                        stack.append(m)
            seen |= comp
            best = max(best, comp, key=len)
        self.coord = {n: c for n, c in self.coord.items() if n in best}
        self.adj = {n: e for n, e in self.adj.items() if n in best}

    def nearest(self, geom) -> int:
        """Nearest node inside the polygon if any, else nearest to its representative point."""
        inside = [
            n for n, (la, lo) in self.coord.items() if geom.contains(Point(lo, la))
        ]
        pt = geom.representative_point()
        pool = inside or self.coord
        return min(pool, key=lambda n: haversine_m(pt.y, pt.x, *self.coord[n]))

    def path(self, src: int, dst: int) -> list[tuple[float, float]]:
        dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
        while pq:
            d, n = heapq.heappop(pq)
            if n == dst:
                break
            if d > dist[n]:
                continue
            for m, w in self.adj.get(n, []):
                if d + w < dist.get(m, math.inf):
                    dist[m], prev[m] = d + w, n
                    heapq.heappush(pq, (d + w, m))
        if dst not in dist:
            raise ValueError("no path")
        nodes = [dst]
        while nodes[-1] != src:
            nodes.append(prev[nodes[-1]])
        return [self.coord[n] for n in reversed(nodes)]


def _offset(lat: float, lon: float, north: float, east: float) -> tuple[float, float]:
    return (
        lat + math.degrees(north / EARTH_RADIUS_M),
        lon + math.degrees(east / (EARTH_RADIUS_M * math.cos(math.radians(lat)))),
    )


def simulate(
    route: list[tuple[float, float]],
    mode: str,
    stop_start: float,
    stop_end: float,
    noise: Noise,
    rng: random.Random,
    t0: float = 1_765_870_200.0,
):
    """Walk the route at a mode-typical speed, pausing at the ends. Returns noisy fixes
    and the clean (true) positions sampled at the same times."""
    speed = rng.uniform(1.1, 1.5) if mode == "walk" else rng.uniform(7.0, 11.0)
    dt = 2.0 if mode == "walk" else 1.0
    true: list[tuple[float, float, float]] = []  # (t, lat, lon)
    t = t0
    for _ in range(int(stop_start / dt)):
        true.append((t, *route[0]))
        t += dt
    carry = 0.0
    for (la1, lo1), (la2, lo2) in zip(route, route[1:], strict=False):
        seg = haversine_m(la1, lo1, la2, lo2)
        s = carry
        while s < seg:
            f = s / seg
            true.append((t, la1 + f * (la2 - la1), lo1 + f * (lo2 - lo1)))
            t += dt
            s += speed * dt
        carry = s - seg
    for _ in range(int(stop_end / dt) + 1):
        true.append((t, *route[-1]))
        t += dt

    fixes: list[Fix] = []
    jump_left, jump_vec, drop_until, jump_confident = 0, (0.0, 0.0), -1.0, False
    for tt, la, lo in true:
        if tt < drop_until:
            continue
        if rng.random() < noise.drop_rate:
            drop_until = tt + rng.uniform(*noise.drop_s)
            continue
        if jump_left == 0 and rng.random() < noise.jump_rate:
            r, a = rng.uniform(*noise.jump_m), rng.uniform(0, 2 * math.pi)
            jump_left, jump_vec = rng.randint(1, 3), (r * math.cos(a), r * math.sin(a))
            jump_confident = rng.random() < noise.confident_jump_frac
        n, e = rng.gauss(0, noise.sigma_m), rng.gauss(0, noise.sigma_m)
        acc = max(3.0, noise.sigma_m * 1.5 + rng.gauss(0, 2))
        if jump_left:
            n, e = n + jump_vec[0], e + jump_vec[1]
            jump_left -= 1
            if not jump_confident:
                acc = rng.uniform(50, 150)
        fixes.append(Fix(tt, *_offset(la, lo, n, e), round(acc, 1)))
    return fixes, true


def route_for(
    sc: Scenario, graphs: dict[str, Graph], zones: dict
) -> list[tuple[float, float]]:
    g = graphs[sc.mode]
    a = g.nearest(shape(zones[sc.start]["geometry"]))
    b = g.nearest(shape(zones[sc.end]["geometry"]))
    return g.path(a, b)


def main() -> None:
    zones = load_zones()
    osm = fetch_network()
    graphs = {m: Graph(osm, m) for m in ("walk", "ride")}
    for sc in SCENARIOS:
        route = route_for(sc, graphs, zones)
        rng = random.Random(sc.seed)
        fixes, _ = simulate(
            route,
            sc.mode,
            sc.stops.get(sc.start, 0),
            sc.stops.get(sc.end, 0),
            Noise(),
            rng,
        )
        out = ROOT / "data/traces" / sc.split / f"synthetic_{sc.name}"
        out.with_suffix(".gpx").write_text(to_gpx(fixes, f"synthetic {sc.name}"))
        length = sum(
            haversine_m(*p, *q) for p, q in zip(route, route[1:], strict=False)
        )
        out.with_suffix(".truth.json").write_text(
            json.dumps(
                {
                    "synthetic": True,
                    "note": "Route follows real OSM streets; GPS noise is simulated.",
                    "source": "Route geometry © OpenStreetMap contributors, ODbL",
                    "scenario": asdict(sc),
                    "noise": asdict(Noise()),
                    "route": [[round(la, 7), round(lo, 7)] for la, lo in route],
                }
            )
            + "\n"
        )
        print(
            f"{sc.split:8} {sc.name:34} {length / 1000:5.2f} km  {len(fixes):5} fixes"
        )


if __name__ == "__main__":
    main()
