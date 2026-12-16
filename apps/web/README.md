# Xplore web client

React + TypeScript + Vite PWA. MapLibre GL renders a Protomaps PMTiles extract of Dehradun (`public/dehradun.pmtiles`), so no tile server is involved. h3-js draws the fog.

```bash
npm ci
npm run dev          # http://localhost:5173 (API at VITE_API_URL, default http://localhost:8000)
npm test             # vitest: geo parity with the Python geo-core
npm run build && npx playwright test                              # e2e against the built app, no API
E2E_API_URL=http://localhost:8000 npx playwright test e2e/sync.spec.ts   # also needs the API running
```

- `src/geo.ts` re-implements the server's filter pipeline so replay works with no API. `src/geo.test.ts` checks it against a fixture the Python code writes (`scripts/export_content.py`).
- `public/content.json` (zones, check-in areas, cells, pipeline settings) and `src/parity.fixture.json` are generated. Re-run `apps/api/.venv/bin/python apps/web/scripts/export_content.py` after changing zones, quests or the pipeline.
- Re-extract the basemap: `pmtiles extract https://build.protomaps.com/<YYYYMMDD>.pmtiles public/dehradun.pmtiles --bbox=77.95,30.25,78.12,30.42 --maxzoom=15`
