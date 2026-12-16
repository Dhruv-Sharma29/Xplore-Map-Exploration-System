# Architecture

```mermaid
flowchart LR
  subgraph Client["Web PWA (apps/web)"]
    GPS["Geolocation API<br/>+ Wake Lock"] --> Pipe["geo.ts<br/>filters, H3 cells, check-ins"]
    GPX["GPX file / bundled<br/>synthetic samples"] --> Pipe
    Pipe --> Map["MapLibre GL<br/>fog layer (h3-js)"]
    Pipe --> Queue["IndexedDB queue"]
    Tiles["dehradun.pmtiles<br/>(bundled, 3.2 MB)"] --> Map
  end
  Queue -- "POST /batches<br/>(batch_id, idempotent)" --> API
  subgraph Server["API (apps/api)"]
    API["FastAPI + FastAPI-Users"] --> Core["xplore.geo<br/>pure geo-core"]
    API --> Quests["xplore.quests<br/>pure engine"]
    API --> DB[("PostgreSQL + PostGIS")]
  end
  Data["data/<br/>zones (OSM), quests (YAML)"] --> API
  Data --> Client
```

## Pieces

| Piece | Where | What it does |
|---|---|---|
| Geo-core | `apps/api/xplore/geo/` | Pure Python, no I/O. GPX parsing, accuracy gate, travel-mode speed gate (accuracy-aware), smoothing, H3 snapping with bounded gap fill, zone cells and coverage, dwell + walking-pace check-ins. 100% line coverage. |
| Quest engine | `apps/api/xplore/quests.py` | Pure `(quest, state, event) -> (state, events)`. Rules: `checkin`, `zone_coverage`, `sequence`, `time_window`. Time comes from events, never the clock. |
| API | `apps/api/xplore/main.py`, `ingest.py` | Auth, idempotent batch ingest, progress, zones, quests, badges, export, delete account. |
| Database | Alembic `migrations/` | `explored_cells` (user, h3) is the long-term record. `raw_points` lives 7 days. See `docs/privacy.md`. |
| Web client | `apps/web/` | MapLibre + PMTiles basemap, h3-js fog, replay and live walk modes, offline queue. `src/geo.ts` mirrors the Python pipeline. A parity test keeps the two in step. |
| Content | `data/zones/*.geojson`, `data/quests/*.yaml`, `data/city.geojson` | Version-controlled and reviewed like code. Zones come from OSM via `fetch_zones.py`. |
| Evaluation | `eval/` | Naive vs filtered on tuning and heldout traces. Today all traces are synthetic. |

## Ingest, step by step

1. The client sends up to 5,000 fixes with a client-generated `batch_id`.
2. The server claims the `batch_id` (`INSERT … ON CONFLICT DO NOTHING`). A repeat returns `duplicate: true` and changes nothing. The same id from another user gets a 409.
3. Raw points older than 7 days are deleted.
4. The user's raw points from the previous 30 minutes are re-read as context, so the speed gate, gap fill and dwell detection work across batch boundaries.
5. The filtered pipeline produces accepted fixes, then H3 res-10 cells. New cells are inserted with `ON CONFLICT DO NOTHING`.
6. Zones near the batch (PostGIS `ST_Intersects` with the batch envelope) are checked for visits. A visit's start time is stable, so a longer dwell updates the same row.
7. Check-ins and the new zone coverage go through the quest engine. Changed progress is upserted. Emitted events go back to the client.

## Key decisions

- [ADR-0001](adr/0001-h3-grid.md): H3 resolution 10
- [ADR-0002](adr/0002-web-first.md): web PWA first, native iOS later
- [decisions.md](decisions.md): smaller calls (zone substitutions, check-in margin, PostGIS image, and so on)

## Why the pipeline exists twice (Python and TypeScript)

Replay has to work with no server: on a static host, when the API sleeps, or for a reviewer on the other side of the world. So the filters run in the browser too. The server stays the authority for anything saved. `apps/web/scripts/export_content.py` writes a fixture from the Python code, and `src/geo.test.ts` fails if the TypeScript port disagrees on accepted fixes, cells (filtered and naive) or check-ins in any zone.
