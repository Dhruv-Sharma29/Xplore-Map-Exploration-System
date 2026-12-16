from xplore.geo.fix import Fix, distance_m

MAX_SPEED_MS = {"walk": 12 / 3.6, "ride": 60 / 3.6}
DEFAULT_MAX_ACCURACY_M = 40.0
# After this many rejections in a row, assume the anchor itself was the bad fix and re-anchor.
REANCHOR_AFTER = 5


def accuracy_filter(fixes: list[Fix], max_accuracy_m: float = DEFAULT_MAX_ACCURACY_M) -> list[Fix]:
    """Drop fixes whose reported accuracy is worse than the limit. Unknown accuracy passes."""
    return [f for f in fixes if f.accuracy_m is None or f.accuracy_m <= max_accuracy_m]


def implied_speed(a: Fix, b: Fix) -> float:
    """Speed between two fixes counting only movement beyond their mean reported accuracy, so
    jitter while standing still doesn't look like motion (found in the replay preview)."""
    slack = ((a.accuracy_m or 0.0) + (b.accuracy_m or 0.0)) / 2
    return max(0.0, distance_m(a, b) - slack) / (b.t - a.t)


def speed_filter(fixes: list[Fix], mode: str = "walk", anchor: Fix | None = None) -> list[Fix]:
    """Drop fixes implying a speed above the travel-mode limit from the last accepted fix.

    `anchor` is the last accepted fix from an earlier batch; it is not returned.
    """
    max_speed = MAX_SPEED_MS[mode]
    kept: list[Fix] = []
    last = anchor
    rejected = 0
    for f in fixes:
        if last is not None:
            dt = f.t - last.t
            if dt <= 0:
                continue
            if implied_speed(last, f) > max_speed and rejected < REANCHOR_AFTER:
                rejected += 1
                continue
        kept.append(f)
        last, rejected = f, 0
    return kept


def smooth(fixes: list[Fix], window: int = 3) -> list[Fix]:
    """Centred moving average on lat/lon. Window 1 is a no-op."""
    if window <= 1 or len(fixes) < 3:
        return list(fixes)
    half = window // 2
    out = []
    for i, f in enumerate(fixes):
        seg = fixes[max(0, i - half) : i + half + 1]
        out.append(
            Fix(
                f.t,
                sum(s.lat for s in seg) / len(seg),
                sum(s.lon for s in seg) / len(seg),
                f.accuracy_m,
            )
        )
    return out
