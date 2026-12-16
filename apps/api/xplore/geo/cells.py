from collections import Counter

import h3

from xplore.geo.fix import Fix, distance_m

MAX_GAP_M = 250.0
MAX_GAP_S = 60.0


def cell_of(f: Fix, res: int) -> int:
    return int(h3.str_to_int(h3.latlng_to_cell(f.lat, f.lon, res)))


def explore_cells(
    fixes: list[Fix],
    res: int = 10,
    max_gap_m: float = MAX_GAP_M,
    max_gap_s: float = MAX_GAP_S,
    min_hits: int = 1,
) -> set[int]:
    """Cells revealed by a sequence of fixes.

    A cell is explored if it holds >= min_hits fixes, or lies on the grid path between two
    consecutive fixes that are closer than max_gap_m and max_gap_s. Longer gaps are not
    filled: we don't know where the user went.
    """
    hits = Counter(cell_of(f, res) for f in fixes)
    explored = {c for c, n in hits.items() if n >= min_hits}
    for a, b in zip(fixes, fixes[1:], strict=False):
        if distance_m(a, b) >= max_gap_m or b.t - a.t >= max_gap_s:
            continue
        ca, cb = h3.int_to_str(cell_of(a, res)), h3.int_to_str(cell_of(b, res))
        try:
            explored.update(h3.str_to_int(c) for c in h3.grid_path_cells(ca, cb))
        except h3.H3BaseException:  # pragma: no cover - only across pentagons, not in a city
            explored.update({h3.str_to_int(ca), h3.str_to_int(cb)})
    return explored


def cell_area_m2(res: int) -> float:
    return float(h3.average_hexagon_area(res, unit="m^2"))
