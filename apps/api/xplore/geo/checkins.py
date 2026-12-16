from dataclasses import dataclass

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep

from xplore.geo.fix import Fix

MIN_FIXES = 2
MIN_DWELL_S = 60.0
MAX_GAP_S = 120.0  # a longer silence inside the zone ends the visit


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
) -> list[Checkin]:
    """Visits with >= min_fixes consecutive fixes inside the zone spanning >= min_dwell_s."""
    inside = prep(geom)
    out: list[Checkin] = []
    run: list[Fix] = []

    def close() -> None:
        if len(run) >= min_fixes and run[-1].t - run[0].t >= min_dwell_s:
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
    return detect_checkins(fixes, geom, min_fixes=1, min_dwell_s=0)
