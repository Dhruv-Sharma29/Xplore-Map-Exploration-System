from xplore.geo.cells import explore_cells
from xplore.geo.filters import DEFAULT_MAX_ACCURACY_M, accuracy_filter, smooth, speed_filter
from xplore.geo.fix import Fix

# Set from the eval tuning split (eval/results/synthetic_results.md); the web client reads the
# same values from content.json so replay matches the server.
DEFAULT_SMOOTH_WINDOW = 3


def naive_cells(fixes: list[Fix], res: int = 10) -> set[int]:
    """Baseline: reveal every raw fix and interpolate across every gap."""
    return explore_cells(fixes, res, max_gap_m=float("inf"), max_gap_s=float("inf"))


def accepted_fixes(
    fixes: list[Fix],
    mode: str = "walk",
    max_accuracy_m: float = DEFAULT_MAX_ACCURACY_M,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    anchor: Fix | None = None,
) -> list[Fix]:
    return smooth(speed_filter(accuracy_filter(fixes, max_accuracy_m), mode, anchor), smooth_window)


def filtered_cells(
    fixes: list[Fix],
    res: int = 10,
    mode: str = "walk",
    max_accuracy_m: float = DEFAULT_MAX_ACCURACY_M,
    smooth_window: int = DEFAULT_SMOOTH_WINDOW,
    min_hits: int | None = None,
) -> set[int]:
    """Filtered pipeline: accuracy -> speed -> (smooth) -> snap with bounded gap fill.
    min_hits defaults to 1 at res <= 10 and 2 at finer resolutions (plan §5.1)."""
    ok = accepted_fixes(fixes, mode, max_accuracy_m, smooth_window)
    hits = min_hits if min_hits is not None else (1 if res <= 10 else 2)
    return explore_cells(ok, res, min_hits=hits)
