# Evaluation results: SYNTHETIC traces

> **Synthetic.** Routes follow real OSM streets in Dehradun, but the GPS noise is
> simulated (Gaussian jitter, jumps, dropouts). These numbers show the pipeline
> behaves as designed on a known noise model. They are **not** evidence about real
> phones in Dehradun. Real recordings will replace them (docs/TODO-OWNER.md).

Traces: 6 tuning, 4 heldout (synthetic).
Tuned on the tuning split only: max accuracy = 40 m, smoothing window = 3.

## Headline (heldout, synthetic, H3 res 10)

| Metric | Naive | Filtered |
|---|---|---|
| False reveal (ha per km of route) | 5.11 | 0.04 |
| Missed route cells | 2.1% | 3.5% |
| Real check-ins detected | 6/6 | 6/6 |
| Drive-by check-ins (false) | 7 | 0 |

False-reveal reduction: **99.2%** (plan target ≥ 50%). Recall change: -1.4 pp (plan target: lose ≤ 10 pp).

## Per trace (heldout, synthetic, res 10)

| Trace | Mode | km | False ha/km naive | filtered | Missed naive | filtered |
|---|---|---|---|---|---|---|
| synthetic_ride_isbt_clocktower | ride | 6.23 | 1.21 | 0.00 | 0.0% | 0.0% |
| synthetic_ride_pacificmall_sahastradhara | ride | 9.05 | 2.49 | 0.17 | 8.5% | 14.1% |
| synthetic_walk_paradeground_clocktower | walk | 1.06 | 2.84 | 0.00 | 0.0% | 0.0% |
| synthetic_walk_railway_paltan | walk | 0.97 | 13.90 | 0.00 | 0.0% | 0.0% |

## H3 resolution (heldout, synthetic, filtered pipeline)

| Res | Avg cell area | False reveal (ha/km) | Missed | Cells revealed (mean) |
|---|---|---|---|---|
| 10 | 15,048 m² | 0.04 | 3.5% | 36 |
| 11 | 2,150 m² | 0.05 | 10.4% | 93 |

Res 11 uses min_hits = 2 (plan §5.1). Naive at res 11 for reference: false 1.92 ha/km, missed 5.9%.

## Tuning grid (tuning split, synthetic, res 10)

| Max accuracy | Smooth | False ha/km | Missed | Naive missed |
|---|---|---|---|---|
| 20 m | 1 | 0.00 | 12.4% | 3.5% |
| 20 m | 3 | 0.04 | 8.1% | 3.5% |
| 30 m | 1 | 0.00 | 12.4% | 3.5% |
| 30 m | 3 | 0.04 | 8.1% | 3.5% |
| 40 m | 1 | 0.00 | 12.4% | 3.5% |
| 40 m | 3 | 0.04 | 8.1% | 3.5% |
| 60 m | 1 | 0.00 | 12.4% | 3.5% |
| 60 m | 3 | 0.04 | 8.1% | 3.5% |
| none | 1 | 0.00 | 12.4% | 3.5% |
| none | 3 | 0.04 | 8.1% | 3.5% |


## Noise robustness (heldout routes, synthetic, 3 seeds each)

![sigma](synthetic_noise_sigma_m.png)

![jumps](synthetic_noise_jump_rate.png)

Definitions: a revealed cell is *false* if it doesn't touch a 30 m buffer around the
true route; *missed* is the share of cells the true route passes through that were not
revealed. A *drive-by* is a detected check-in at a zone the route only passed through.
