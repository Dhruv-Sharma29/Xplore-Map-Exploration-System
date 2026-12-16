# Evaluation harness

Compares the **naive** pipeline (reveal every raw fix, interpolate across every gap, count any fix inside a zone as a check-in) with the **filtered** one (accuracy gate → speed gate → smoothing → bounded gap fill; dwell + walking-pace check-ins).

```bash
apps/api/.venv/bin/python eval/synth.py      # regenerate synthetic traces (needs Overpass once)
apps/api/.venv/bin/python eval/run_eval.py   # metrics, tuning, curves -> eval/results/
```

## Data

- `data/traces/tuning/`: used only to choose the max-accuracy and smoothing settings. Rule (fixed before looking at heldout): among settings that cut false reveal by ≥ 50% versus naive and lose ≤ 10 pp recall, take the lowest missed rate. Ties go to the plan default of 40 m.
- `data/traces/heldout/`: every reported number comes from here.

Right now **every trace is synthetic** (`synthetic_*.gpx`). The routes are shortest paths on the real OSM road network between real zones. The GPS noise is simulated: Gaussian jitter, jump bursts (half of them reporting good accuracy, the hard case), and dropouts. Each `.truth.json` sidecar holds the clean route and says `"synthetic": true`.

`run_eval.py` refuses to mix real and synthetic traces in one report. When real recordings arrive (see `docs/TODO-OWNER.md`), report them separately.

## Metrics

- **False reveal:** explored cells that don't touch a 30 m buffer around the true route, in hectares per km of route.
- **Missed reveal:** share of cells the true route passes through that were not revealed.
- **Check-ins:** truth applies the detector's own rule (≥ 60 s inside at walking pace or slower) to the *clean* positions. A *drive-by* is a detected check-in at a zone the route only passed through.

## What the synthetic results show, and what they don't

They show the filters do what they were designed to do under a known noise model. That includes one failure mode worth knowing: once a phone's *reported* accuracy is worse than the 40 m gate (σ ≥ 30 m here), the filtered pipeline drops nearly everything. They say nothing about how real phones behave in Dehradun's streets. That needs real recordings.
