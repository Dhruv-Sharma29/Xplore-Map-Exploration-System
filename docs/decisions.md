# Decisions log

Small decisions made while building v2, mostly where something blocked the plan as written. Bigger, longer-lived choices get an ADR in `docs/adr/`.

| # | Date | Decision | Why |
|---|---|---|---|
| D1 | 2026-12-16 | Zones (plan phase 3) were fetched before the eval harness was finished (phase 2). | Check-in metrics need real zone polygons for ground truth. |
| D2 | 2026-12-16 | GPX accuracy = HDOP × 5 m. | GPX 1.1 has no accuracy field, only HDOP. 5 m is a typical phone UERE. If a logger writes a vendor accuracy extension, read that instead. |
| D3 | 2026-12-16 | Robber's Cave, Tapkeshwar, Maldevta, Mindrolling Monastery (as a whole) and Malsi are **not** zones under those names. | Overpass on 2026-12-16 found them only as **nodes** (points), not polygons. The rule is real OSM polygons only. Substitutes that are real OSM polygons: *Mindrolling (Shedra) College's Shrine* (way/1416315508) and an unnamed `tourism=zoo` polygon at Malsi (way/1274650406, named "Dehradun Zoo, Malsi" by Xplore and marked so in its properties). Adding these places to OSM as polygons would be a real contribution. |
| D4 | 2026-12-16 | Paltan Bazaar and Rajpur Road are **derived** zones: a 40 m buffer around real OSM road ways, marked `"geometry": "derived"`. | They are streets, so OSM has lines, not areas. A buffer around the real line is reproducible and honest. A hand-drawn polygon wouldn't be either. |
| D5 | 2026-12-16 | The Rajpur Road corridor uses the OSM ways named "Rajpur-Mussoorie Road" / "Rajpur Road", clipped to a bbox from the Clock Tower to Rajpur (11 ways). | In OSM the main road is named "Rajpur-Mussoorie Road". The bbox stops the corridor before the climb to Mussoorie. |
| D6 | 2026-12-16 | Exploration % uses the plan's study bbox (30.27–30.41 N, 77.97–78.10 E, 12,134 res-10 cells) in `data/city.geojson`. | No admin_level 7–9 boundary for Dehradun city was found in OSM. |
| D7 | 2026-12-16 | Check-ins use the zone polygon grown by 25 m (`CHECKIN_MARGIN_M`). | Several real OSM zones are smaller than GPS error (Ghanta Ghar is a single building). Without a margin they could never be checked into. Coverage % still uses the exact polygon. |
| D8 | 2026-12-16 | No separate `pois` table. Check-ins are per zone. | The plan's POIs and zones overlap. Zones already carry the check-in rule. Add POIs if a quest ever needs a point inside a zone. |
| D9 | 2026-12-16 | PostGIS image `imresamu/postgis:17-3.5` (multi-arch) for Compose and tests. | `postgis/postgis` publishes amd64 only, which runs under emulation on Apple Silicon. |
| D10 | 2026-12-16 | Raw-point TTL is enforced by a `DELETE` on each ingest, not a scheduled job. | One query, no extra infrastructure. Move it to a cron if ingest volume ever makes it slow. |
| D11 | 2026-12-16 | The ingest re-reads the user's last 30 minutes of raw points as context. | The speed filter, gap fill and dwell detection then work across batch boundaries (a visit split over two uploads still counts). |
| D12 | 2026-12-16 | The v1 Maven CI job (3-OS matrix) was replaced by the v2 workflow, keeping its concurrency, permissions and timeout settings. | v1 is preserved at the `v1.0-javafx` tag; its Java files are removed in the final docs phase. |
| D13 | 2026-12-16 | Real traces are evaluated from a hand-drawn truth route plus hand-labelled visits (`eval/make_truth.py`), reported in `real_results.md`, never mixed with synthetic. | Real recordings have no simulator to recover clean positions from. |
| D14 | 2026-12-16 | v1 Java sources, resources and screenshots were removed from `main`. | v2 replaces them. They remain at the `v1.0-javafx` tag. |
