from dataclasses import dataclass

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep

from xplore.geo.filters import MAX_SPEED_MS
from xplore.geo.fix import Fix, distance_m

MIN_FIXES = 2
MIN_DWELL_S = 60.0
MAX_GAP_S = 120.0  # a longer silence inside the zone ends the visit
# A visit must also be at walking pace or slower (net displacement / time), so riding along a
# long zone such as a road corridor for a minute is not a check-in. Found by the eval harness.
MAX_NET_SPEED_MS = MAX_SPEED_MS["walk"]


@dataclass(frozen=True, slots=True)
class Checkin:
    start: float
    end: float

    @property
    def dwell_s(self) -> float:
        return self.end - self.start


def detect_checkins(
    fixes: list[Fix],
    geom: BaseGeometry,
    min_fixes: int = MIN_FIXES,
    min_dwell_s: float = MIN_DWELL_S,
    max_gap_s: float = MAX_GAP_S,
    max_net_speed_ms: float = MAX_NET_SPEED_MS,
) -> list[Checkin]:
    """Visits: >= min_fixes consecutive fixes inside the zone spanning >= min_dwell_s, at no
    more than walking pace overall."""
    inside = prep(geom)
    out: list[Checkin] = []
    run: list[Fix] = []

    def close() -> None:
        dwell = run[-1].t - run[0].t if run else 0.0
        if (
            len(run) >= min_fixes
            and dwell >= min_dwell_s
            and distance_m(run[0], run[-1]) <= max_net_speed_ms * dwell
        ):
            out.append(Checkin(run[0].t, run[-1].t))
        run.clear()

    for f in fixes:
        if not inside.contains(Point(f.lon, f.lat)):
            close()
            continue
        if run and f.t - run[-1].t > max_gap_s:
            close()
        run.append(f)
    close()
    return out


def naive_checkins(fixes: list[Fix], geom: BaseGeometry) -> list[Checkin]:
    """Baseline: any single fix inside the zone counts (what v1 effectively did)."""
    return detect_checkins(fixes, geom, min_fixes=1, min_dwell_s=0, max_net_speed_ms=float("inf"))
