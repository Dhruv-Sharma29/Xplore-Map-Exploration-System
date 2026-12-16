import math

from xplore.geo.fix import EARTH_RADIUS_M, Fix

# Clock Tower (Ghantaghar), Dehradun
ORIGIN = (30.3243, 78.0419)


def offset(lat: float, lon: float, north_m: float, east_m: float) -> tuple[float, float]:
    dlat = math.degrees(north_m / EARTH_RADIUS_M)
    dlon = math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lat + dlat, lon + dlon


def straight_walk(
    n: int, step_m: float = 5.0, dt: float = 5.0, acc: float | None = 5.0
) -> list[Fix]:
    """n fixes heading east from ORIGIN, step_m apart, dt seconds apart."""
    out = []
    for i in range(n):
        lat, lon = offset(*ORIGIN, 0, i * step_m)
        out.append(Fix(1_700_000_000 + i * dt, lat, lon, acc))
    return out
