# Xplore

**Lift the fog over Dehradun, one block at a time.** A location-based exploration game for students new to the city: real GPS, a real map, fog of war on an H3 hex grid, and a GPS-noise pipeline measured against a naive baseline.

![Replaying a synthetic walk from the Railway Station to Paltan Bazaar: blocks clear through the fog, the compass points to the nearest unfound place, kept fixes in blue, rejected in red, and the extra cells an unfiltered tracker would reveal as red dashes](docs/media/replay.gif)

**Play it:** [xplore-virid.vercel.app](https://xplore-virid.vercel.app). Replay and live walk mode work in any browser. Sign-in and sync need the API, which isn't deployed yet (see [docs/TODO-OWNER.md](docs/TODO-OWNER.md)).

---

## Why this exists

Fog-of-war exploration apps already exist and are mature (Fog of World, FogMap, FOWIRL, and others; see the [teardown](docs/teardown.md)). Fog of war alone is not new. Xplore's bet is narrower:

1. **Noise handling with numbers behind it.** Competitors leave GPS glitches for the user to erase by hand. Xplore filters them automatically and measures the effect (below).
2. **Local content.** 20 real Dehradun zones from OpenStreetMap and 13 quests written for people new to the city.
3. **Works in any phone browser.** Every polished fog app found is iPhone-only.

The target user (first- and second-year students who moved to Dehradun) is an **assumption from desk research**. No user interviews have been done yet. See the [PRD](docs/PRD.md).

## How it plays

- **Fog of war.** Dehradun starts under cloud. Every H3 block you walk through clears, and the edge of what you've uncovered glows as your frontier.
- **Places to discover.** 20 real places hide in the fog as **?** markers. Spend a minute in one at walking pace and it's discovered and named on your map.
- **A compass, not a route.** The HUD points to the nearest place you haven't found, with its distance and direction. You choose how to get there.
- **Ranks.** Cleared blocks raise your rank from Newcomer through Wanderer, Explorer, Pathfinder and Surveyor to Cartographer (Dehradun is home to the Survey of India).
- **Quests.** 13 quests, each listing the places it needs: visit two in order within an hour, cover half of Rajpur Road, reach Parade Ground before 8 am. The server checks them, so they can't be faked from a replay.

The design choices behind this (hinting at what the fog hides, a compass over hand-holding markers, celebrating only real discoveries, 1–3 km sessions) are drawn from exploration-game writing and location-based game research. They are design inputs, not results Xplore has measured.

## Results (synthetic)

> **These numbers come from synthetic traces.** The routes follow real OSM streets in Dehradun between real zones, but the GPS noise is simulated: jitter σ = 8 m, 1% jump bursts of 150–600 m (half of them reporting good accuracy), and dropouts. They show the pipeline does what it was designed to do. They are not evidence about real phones yet. Real recordings are the first item in [TODO-OWNER](docs/TODO-OWNER.md).

Heldout split (4 traces: 2 walks, 2 rides), H3 resolution 10. Settings were tuned on a separate tuning split (6 traces).

| Metric | Naive | Filtered |
|---|---|---|
| False reveal (ha per km of route) | 5.11 | **0.04** (−99.2%) |
| Missed route cells | 2.1% | 3.5% (−1.4 pp) |
| Real visits detected as check-ins | 6/6 | 6/6 |
| Drive-by check-ins (false) | 7 | **0** |

Plan targets were ≥ 50% fewer false reveals for ≤ 10 pp recall lost, and no drive-by check-ins. Full tables, the tuning grid and per-trace numbers are in [eval/results/synthetic_results.md](eval/results/synthetic_results.md).

![Noise robustness vs jitter](eval/results/synthetic_noise_sigma_m.png)

**A failure mode the curves show:** once a phone's *reported* accuracy is worse than the 40 m gate (σ ≥ 30 m here), the filtered pipeline drops almost every fix. Real phones in dense streets may hit this, and real traces will tell.

**What the evaluation changed:** two problems found by measuring, not by reading the code:
- Riding along a corridor zone (Rajpur Road) for over a minute counted as a check-in. Check-ins now also require walking pace (net displacement / dwell).
- The replay view showed the speed gate rejecting ~half the fixes during a stop, because standing-still jitter looks like motion. Speed is now measured beyond the fixes' reported accuracy.

**Product metrics** (activation, weekly exploration, D7 retention): **not measured.** There has been no field test.

## How it works

```mermaid
flowchart LR
  GPS["Phone GPS / GPX replay"] --> Pipe["Filters: accuracy → speed → smoothing<br/>→ H3 res 10 + bounded gap fill"]
  Pipe --> Fog["MapLibre fog layer<br/>(bundled PMTiles basemap)"]
  Pipe --> Queue["IndexedDB queue"] -- "POST /batches (idempotent)" --> API["FastAPI"]
  API --> Core["same pipeline + quest engine"] --> DB[("PostGIS: cells, not tracks")]
```

- **Geo-core** (`apps/api/xplore/geo`): pure Python, 100% line coverage. Raw fixes → accuracy gate (40 m) → travel-mode speed gate (walk 12 km/h, ride 60 km/h) → moving average → H3 cells, with gaps filled only if < 250 m and < 60 s.
- **Check-ins:** ≥ 2 fixes and ≥ 60 s inside a zone (grown by 25 m for GPS error), at walking pace.
- **Quests** (`apps/api/xplore/quests.py`, `data/quests/*.yaml`): a pure function `(state, event) → (state, events)` with `checkin`, `zone_coverage`, `sequence` and `time_window` rules, plus property tests.
- **Web** (`apps/web`): React + TypeScript + Vite PWA, MapLibre with a 3.2 MB Protomaps extract of Dehradun (never `tile.openstreetmap.org`). The pipeline is ported to TypeScript so replay runs offline. A parity test keeps it identical to the Python code.

More: [architecture](docs/architecture.md) · [ADR-0001: H3 res 10](docs/adr/0001-h3-grid.md) · [ADR-0002: web first](docs/adr/0002-web-first.md) · [decisions log](docs/decisions.md)

## Privacy and threat model

The server keeps **explored hex cells, not your track**. Raw fixes are deleted after 7 days. Replayed GPX files never leave the browser. You can export everything or delete your account (all data cascades). **GPS spoofing can't be prevented in a web client:** the browser reports whatever location it's given, and the speed and accuracy gates only discourage casual cheating. Details: [docs/privacy.md](docs/privacy.md).

## Run it

```bash
cd apps/web && npm ci && npm run dev        # replay works with just this
```

The API and database need Docker:

```bash
cp infra/.env.example infra/.env            # then set POSTGRES_PASSWORD and XPLORE_JWT_SECRET
docker compose -f infra/docker-compose.yml --env-file infra/.env up --build
```

API docs at http://localhost:8000/docs.

## Tests

| Suite | Count | Command |
|---|---|---|
| Geo-core + quests (pytest, hypothesis) | 48 | `cd apps/api && uv run pytest tests/test_geo.py tests/test_quests.py` |
| API integration (real PostGIS) | 10 | `XPLORE_TEST_DATABASE_URL=postgresql+asyncpg://… uv run pytest tests/integration` |
| Web unit (vitest, incl. Python parity) | 7 | `cd apps/web && npm test` |
| End-to-end (Playwright) | 4 (1 needs the API) | `npm run build && npx playwright test` |
| Evaluation | — | `apps/api/.venv/bin/python eval/run_eval.py` |

CI (`.github/workflows/ci.yml`) runs on every push: ruff, mypy, tsc, unit, integration against a PostGIS service container, build, e2e.

## v1 → v2

v1 (kept in the history at [`dfde817`](../../tree/dfde817)) was a JavaFX classroom prototype. A review of it found:

| v1 | v2 |
|---|---|
| No real location: a thread moved a dot along a route typed at login | Browser GPS (walk mode) or real GPX files (replay) |
| Hand-drawn map image, not georeferenced, stretched to fit | Vector basemap from OpenStreetMap (PMTiles) |
| Zones were 2 km circles around points, so neighbours unlocked together | 20 zones from real OSM polygons, H3 coverage per zone |
| "Progress" = share of the typed route travelled | Exploration % = explored cells ÷ the study area's 12,134 cells |
| Quests were labels with a progress bar stuck at 0% | YAML quests, a pure rule engine, server-side progress, badges |
| Nothing persisted between launches | Progress stored per user, synced across devices |
| Two infinite non-daemon threads, data races, fog slowing down over time | Stateless pipeline, no background threads |
| 1 test | 65 tests plus 4 e2e, CI across lint, types, unit, integration and e2e |

Worth keeping from v1: its careful salted PBKDF2 password migration. v2 uses a maintained auth library (FastAPI-Users) instead of hand-rolled crypto.

## Credits

- **Arnav Chauhan**: co-author of Xplore v1.
- Map data and zones © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the ODbL. Basemap tiles built by [Protomaps](https://protomaps.com) from OpenStreetMap.
- [Rajdhani](https://fonts.google.com/specimen/Rajdhani) by the Indian Type Foundry (SIL Open Font License), bundled via Fontsource.
- [H3](https://h3geo.org) (Uber), [MapLibre GL JS](https://maplibre.org), [FastAPI](https://fastapi.tiangolo.com), [PostGIS](https://postgis.net).

## Licence

[MIT](LICENSE). OpenStreetMap-derived data (`data/zones/`, `apps/web/public/dehradun.pmtiles`, routes in `data/traces/`) stays under the [ODbL](https://opendatacommons.org/licenses/odbl/).
