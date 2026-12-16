"""Naive vs filtered pipeline evaluation.

Reads traces from data/traces/{tuning,heldout}. Today every trace there is SYNTHETIC
(simulated noise on real OSM routes), so every output file and table is labelled
synthetic. Real recordings go in the same folders without the synthetic_ prefix
(see docs/TODO-OWNER.md) and are reported separately.

Run from the repo root:  apps/api/.venv/bin/python eval/run_eval.py
"""

import json
import math
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
sys.path.insert(0, str(ROOT / "eval"))

import h3
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.geometry import LineString, Polygon, shape
from synth import Noise, load_zones, simulate
from xplore.geo.cells import cell_area_m2
from xplore.geo.checkins import detect_checkins, naive_checkins
from xplore.geo.fix import Fix
from xplore.geo.gpx import parse_gpx
from xplore.geo.pipeline import accepted_fixes, filtered_cells, naive_cells
from xplore.geo.zones import checkin_area

OUT = ROOT / "eval/results"
BUFFER_M = 30.0
MISSED_SLACK = 0.10  # filtered may lose at most 10 pp recall vs naive (plan §7)


class Local:
    """Equirectangular metres around a reference latitude (fine at city scale)."""

    def __init__(self, lat0: float):
        self.kx, self.ky = 111_320 * math.cos(math.radians(lat0)), 110_574.0

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return lon * self.kx, lat * self.ky


class Truth:
    def __init__(self, route: list[list[float]], res: int):
        self.res = res
        self.local = Local(route[0][0])
        line = LineString([self.local.xy(la, lo) for la, lo in route])
        self.length_km = line.length / 1000
        # cells the true path passes through (dense sampling every 2 m)
        self.route_cells = set()
        for i in range(int(line.length // 2) + 1):
            p = line.interpolate(i * 2)
            self.route_cells.add(h3.latlng_to_cell(p.y / self.local.ky, p.x / self.local.kx, res))
        # cells touching the 30 m buffer count as "on route": revealing them is not false
        buf = line.buffer(BUFFER_M)
        k = 1 if res <= 10 else 2
        cand = set().union(*(h3.grid_disk(c, k) for c in self.route_cells))
        self.on_route = {
            c
            for c in cand
            if Polygon([self.local.xy(la, lo) for la, lo in h3.cell_to_boundary(c)]).intersects(buf)
        }

    def score(self, explored_int: set[int]) -> dict:
        explored = {h3.int_to_str(c) for c in explored_int}
        false = explored - self.on_route
        area = cell_area_m2(self.res)
        return {
            "false_ha_per_km": len(false) * area / 1e4 / self.length_km,
            "missed": len(self.route_cells - explored) / len(self.route_cells),
            "cells": len(explored),
        }


_AREAS: dict = {}


def area(zones: dict, slug: str):
    """Check-in area of a zone (polygon + GPS margin), cached."""
    if slug not in _AREAS:
        _AREAS[slug] = checkin_area(shape(zones[slug]["geometry"]))
    return _AREAS[slug]


def checkin_truth(meta: dict, zones: dict) -> tuple[set[str], set[str]]:
    """(zones really visited, zones only passed through).

    Real traces: visits are hand-labelled in the truth file. Synthetic traces: computed from
    the CLEAN positions, as below.

    A visit uses the same definition as the detector, applied to noise-free truth: >= 60 s
    inside the check-in area at walking pace or slower. So a walk through a zone counts, a
    ride along a corridor does not, and a ride with a stop does.
    """
    line = LineString([(lo, la) for la, lo in meta["route"]])
    if not meta.get("synthetic"):
        visits = set(meta["visits"])
        return visits, {s for s in zones if area(zones, s).intersects(line)} - visits
    true = true_positions(meta)
    clean = [Fix(t, la, lo, None) for t, la, lo in true]
    real, passed = set(), set()
    for slug in zones:
        a = area(zones, slug)
        if not a.intersects(line):
            continue
        passed.add(slug)
        if detect_checkins(clean, a, max_gap_s=float("inf")):
            real.add(slug)
    return real, passed - real


def true_positions(meta: dict) -> list[tuple[float, float, float]]:
    """Re-run the (deterministic) simulator to recover the clean positions of a trace."""
    sc, route = meta["scenario"], [tuple(p) for p in meta["route"]]
    noise = Noise(**{k: tuple(v) if isinstance(v, list) else v for k, v in meta["noise"].items()})
    stops = sc["stops"]
    _, true = simulate(
        route,
        sc["mode"],
        stops.get(sc["start"], 0),
        stops.get(sc["end"], 0),
        noise,
        random.Random(sc["seed"]),
    )
    return true


def load_split(split: str) -> list[tuple[str, list, dict]]:
    out = []
    for gpx in sorted((ROOT / "data/traces" / split).glob("*.gpx")):
        truth = gpx.with_suffix(".truth.json")
        meta = json.loads(truth.read_text())
        out.append((gpx.stem, parse_gpx(gpx.read_text()), meta))
    return out


def evaluate(traces, zones, res: int, max_acc: float, smooth_w: int) -> dict:
    rows, ck = [], {"naive": [0, 0, 0], "filtered": [0, 0, 0]}  # [tp, fn, drive_by_fp]
    for name, fixes, meta in traces:
        t = Truth(meta["route"], res)
        mode = meta["scenario"]["mode"] if meta.get("synthetic") else meta["mode"]
        n = t.score(naive_cells(fixes, res))
        f = t.score(filtered_cells(fixes, res, mode, max_acc, smooth_w))
        rows.append(
            {
                "trace": name,
                "mode": mode,
                "km": round(t.length_km, 2),
                "naive": n,
                "filtered": f,
            }
        )
        real, drive_by = checkin_truth(meta, zones)
        ok = accepted_fixes(fixes, mode, max_acc, smooth_w)
        for label, detect, fx in (
            ("naive", naive_checkins, fixes),
            ("filtered", detect_checkins, ok),
        ):
            hit = {s for s in real | drive_by if detect(fx, area(zones, s))}
            ck[label][0] += len(hit & real)
            ck[label][1] += len(real - hit)
            ck[label][2] += len(hit & drive_by)

    def mean(k: str, m: str) -> float:
        return statistics.mean(r[k][m] for r in rows)

    summary = {
        k: {m: mean(k, m) for m in ("false_ha_per_km", "missed", "cells")}
        for k in ("naive", "filtered")
    }
    return {"rows": rows, "summary": summary, "checkins": ck}


def tune(traces, zones) -> tuple[float, int, list]:
    """Plan §7 framing: among settings that cut false reveal by >= 50% vs naive on the tuning
    split, pick the one with the lowest missed rate (ties -> the plan default of 40 m)."""
    grid = []
    for acc in (20, 30, 40, 60, 1e9):
        for sw in (1, 3):
            s = evaluate(traces, zones, 10, acc, sw)["summary"]
            grid.append(
                (
                    acc,
                    sw,
                    s["filtered"]["false_ha_per_km"],
                    s["filtered"]["missed"],
                    s["naive"]["missed"],
                    s["naive"]["false_ha_per_km"],
                )
            )
    ok = [g for g in grid if g[2] <= 0.5 * g[5] and g[3] <= g[4] + MISSED_SLACK]
    best = min(ok or grid, key=lambda g: (round(g[3], 3), abs(g[0] - 40)))
    return best[0], best[1], [g[:5] for g in grid]


def curves(traces, acc: float, sw: int) -> dict:
    """Noise robustness on heldout routes: regenerate traces with varied noise, 3 seeds."""
    out = {}
    for param, values in (
        ("sigma_m", [3, 5, 8, 12, 20, 30, 45, 60]),
        ("jump_rate", [0, 0.005, 0.01, 0.02, 0.04, 0.08]),
    ):
        series = {"naive": [], "filtered": []}
        for v in values:
            acc_n, acc_f, mis_n, mis_f = [], [], [], []
            for _, _, meta in traces:
                sc, route = meta["scenario"], [tuple(p) for p in meta["route"]]
                t = Truth(meta["route"], 10)
                for seed in range(3):
                    noise = Noise(**{param: v})
                    fixes, _ = simulate(
                        route,
                        sc["mode"],
                        sc["stops"].get(sc["start"], 0),
                        sc["stops"].get(sc["end"], 0),
                        noise,
                        random.Random(1000 * sc["seed"] + seed),
                    )
                    n = t.score(naive_cells(fixes))
                    f = t.score(filtered_cells(fixes, 10, sc["mode"], acc, sw))
                    acc_n.append(n["false_ha_per_km"])
                    acc_f.append(f["false_ha_per_km"])
                    mis_n.append(n["missed"])
                    mis_f.append(f["missed"])
            series["naive"].append((statistics.mean(acc_n), statistics.mean(mis_n)))
            series["filtered"].append((statistics.mean(acc_f), statistics.mean(mis_f)))
        out[param] = {"values": values, **series}
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.8))
        for label, style in (("naive", "o--"), ("filtered", "s-")):
            a1.plot(values, [p[0] for p in series[label]], style, label=label)
            a2.plot(values, [100 * p[1] for p in series[label]], style, label=label)
        a1.set(xlabel=param, ylabel="false reveal (ha / km)")
        a2.set(xlabel=param, ylabel="missed route cells (%)")
        a1.legend()
        fig.suptitle(f"SYNTHETIC traces: noise robustness vs {param} (H3 res 10)")
        fig.tight_layout()
        fig.savefig(OUT / f"synthetic_noise_{param}.png", dpi=120)
        plt.close(fig)
    return out


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


CAVEAT = {
    "synthetic": [
        "> **Synthetic.** Routes follow real OSM streets in Dehradun, but the GPS noise is",
        "> simulated (Gaussian jitter, jumps, dropouts). These numbers show the pipeline",
        "> behaves as designed on a known noise model. They are **not** evidence about real",
        "> phones in Dehradun. Real recordings will replace them (docs/TODO-OWNER.md).",
    ],
    "real": [
        "> **Real recordings** by the developer on their own phone. Truth routes were drawn by",
        "> hand afterwards and visits were labelled by hand, so they carry human error. A",
        "> handful of traces from one phone is not a population: treat these as a case study.",
    ],
}


def report(kind: str, tuning: list, heldout: list, zones: dict) -> None:
    acc, sw, grid = tune(tuning, zones)
    res10 = evaluate(heldout, zones, 10, acc, sw)
    res11 = evaluate(heldout, zones, 11, acc, sw)
    noise = curves(heldout, acc, sw) if kind == "synthetic" else {}

    s, c = res10["summary"], res10["checkins"]
    red = 1 - s["filtered"]["false_ha_per_km"] / s["naive"]["false_ha_per_km"]
    lines = [
        f"# Evaluation results: {kind.upper()} traces",
        "",
        *CAVEAT[kind],
        "",
        f"Traces: {len(tuning)} tuning, {len(heldout)} heldout ({kind}).",
        f"Tuned on the tuning split only: max accuracy = "
        f"{'none' if acc > 1e8 else f'{acc:.0f} m'}, smoothing window = {sw}.",
        "",
        f"## Headline (heldout, {kind}, H3 res 10)",
        "",
        "| Metric | Naive | Filtered |",
        "|---|---|---|",
        f"| False reveal (ha per km of route) | {s['naive']['false_ha_per_km']:.2f} | "
        f"{s['filtered']['false_ha_per_km']:.2f} |",
        f"| Missed route cells | {pct(s['naive']['missed'])} | {pct(s['filtered']['missed'])} |",
        f"| Real check-ins detected | {c['naive'][0]}/{c['naive'][0] + c['naive'][1]} | "
        f"{c['filtered'][0]}/{c['filtered'][0] + c['filtered'][1]} |",
        f"| Drive-by check-ins (false) | {c['naive'][2]} | {c['filtered'][2]} |",
        "",
        f"False-reveal reduction: **{pct(red)}** (plan target ≥ 50%). Recall change: "
        f"{100 * (s['naive']['missed'] - s['filtered']['missed']):+.1f} pp "
        f"(plan target: lose ≤ 10 pp).",
        "",
        f"## Per trace (heldout, {kind}, res 10)",
        "",
        "| Trace | Mode | km | False ha/km naive | filtered | Missed naive | filtered |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in res10["rows"]:
        lines.append(
            f"| {r['trace']} | {r['mode']} | {r['km']} | "
            f"{r['naive']['false_ha_per_km']:.2f} | "
            f"{r['filtered']['false_ha_per_km']:.2f} | "
            f"{pct(r['naive']['missed'])} | {pct(r['filtered']['missed'])} |"
        )
    s11 = res11["summary"]
    lines += [
        "",
        f"## H3 resolution (heldout, {kind}, filtered pipeline)",
        "",
        "| Res | Avg cell area | False reveal (ha/km) | Missed | Cells revealed (mean) |",
        "|---|---|---|---|---|",
        f"| 10 | {cell_area_m2(10):,.0f} m² | {s['filtered']['false_ha_per_km']:.2f} | "
        f"{pct(s['filtered']['missed'])} | {s['filtered']['cells']:.0f} |",
        f"| 11 | {cell_area_m2(11):,.0f} m² | {s11['filtered']['false_ha_per_km']:.2f} | "
        f"{pct(s11['filtered']['missed'])} | {s11['filtered']['cells']:.0f} |",
        "",
        "Res 11 uses min_hits = 2 (plan §5.1). Naive at res 11 for reference: "
        f"false {s11['naive']['false_ha_per_km']:.2f} ha/km, missed "
        f"{pct(s11['naive']['missed'])}.",
        "",
        f"## Tuning grid (tuning split, {kind}, res 10)",
        "",
        "| Max accuracy | Smooth | False ha/km | Missed | Naive missed |",
        "|---|---|---|---|---|",
    ]
    for g in grid:
        a = "none" if g[0] > 1e8 else f"{g[0]:.0f} m"
        lines.append(f"| {a} | {g[1]} | {g[2]:.2f} | {pct(g[3])} | {pct(g[4])} |")
    lines += [
        "",
    ]
    if noise:
        lines += [
            "",
            "## Noise robustness (heldout routes, synthetic, 3 seeds each)",
            "",
            "![sigma](synthetic_noise_sigma_m.png)",
            "",
            "![jumps](synthetic_noise_jump_rate.png)",
        ]
    lines += [
        "",
        "Definitions: a revealed cell is *false* if it doesn't touch a 30 m buffer around the",
        "true route; *missed* is the share of cells the true route passes through that were not",
        "revealed. A *drive-by* is a detected check-in at a zone the route only passed through.",
        "",
    ]
    (OUT / f"{kind}_results.md").write_text("\n".join(lines))
    (OUT / f"{kind}_results.json").write_text(
        json.dumps(
            {
                "synthetic": kind == "synthetic",
                "tuned": {"max_accuracy_m": acc, "smooth_window": sw},
                "res10": res10,
                "res11": res11,
                "tuning_grid": grid,
                "noise_curves": noise,
            },
            indent=1,
            default=float,
        )
    )
    print("\n".join(lines[: lines.index("## Per trace " + f"(heldout, {kind}, res 10)")]))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    zones = load_zones()
    for kind in ("synthetic", "real"):
        tuning = [t for t in load_split("tuning") if is_synthetic(t) == (kind == "synthetic")]
        heldout = [t for t in load_split("heldout") if is_synthetic(t) == (kind == "synthetic")]
        if tuning and heldout:
            report(kind, tuning, heldout, zones)
        elif tuning or heldout:
            print(
                f"{kind}: need traces in both tuning/ and heldout/ (have "
                f"{len(tuning)} and {len(heldout)}); skipped"
            )


def is_synthetic(trace: tuple) -> bool:
    name, _, meta = trace
    return bool(name.startswith("synthetic_") and meta.get("synthetic"))


if __name__ == "__main__":
    main()
