# Owner checklist ([ME] items)

These need you: your phone, your feet, your accounts, or your decision. Everything else in the plan is built. Nothing here has been faked: every number in the repo today comes from **synthetic** traces and is labelled that way.

---

## 1. Record 8–10 real GPX walks and rides, then rerun the eval

**Why:** the headline numbers in the README and `eval/results/` are synthetic. Real traces are what make them evidence.

1. Install a GPX logger. On Android, **GPSLogger** (open source, F-Droid or Play Store) or **OsmAnd** both work. Settings: log every **1 s**, GPS only. After a short test recording, open the GPX in a text editor and check the track points contain `<hdop>`, because Xplore reads HDOP as accuracy. If they don't, look for an HDOP or accuracy option in the app's logging settings.
2. Record **8–10 traces** in Dehradun: at least **5 on foot** and **3 on a two-wheeler** (as a passenger, or with the phone mounted, never in your hand while riding). Include:
   - one walk through **Paltan Bazaar** (dense street, the hardest case for GPS)
   - one walk with a **stop of 2+ minutes** inside a zone (for example Gandhi Park or the Clock Tower)
   - one ride **past** a zone without stopping (for example along Rajpur Road), to test drive-bys
3. **Trim** the first and last ~300 m of each trace if they start or end near where you live (GPSLogger and OsmAnd can both trim, or use https://gpx.studio).
4. Split them: about 2/3 into `data/traces/tuning/`, about 1/3 into `data/traces/heldout/`. Name them like `walk_paltan_2027-01-05.gpx`. **Never** use the `synthetic_` prefix.
5. For each trace, draw the route you really took on https://geojson.io (drop the GPX on the map, trace it with the line tool, *Save → GeoJSON*). Then run:
   ```bash
   apps/api/.venv/bin/python eval/make_truth.py data/traces/heldout/walk_paltan_2027-01-05.gpx route.geojson --mode walk --visits paltan-bazaar,clock-tower
   ```
   `--visits` = zones where you really stopped for 60 s or more (slugs are the file names in `data/zones/`).
6. Run the eval. It writes `eval/results/real_results.md` next to the synthetic one:
   ```bash
   apps/api/.venv/bin/python eval/run_eval.py
   ```
7. Replace the headline results table in `README.md` with the real numbers. Keep the synthetic table below it, still labelled synthetic. If the real numbers are worse, publish them anyway and say why. That's more convincing than a perfect synthetic table.
8. Re-check ADR-0001 (res 10 vs 11) against the real table and update its evidence section.

## 2. Test background GPS and Wake Lock on your phone (ADR-0002 revisit trigger)

1. Get the app onto the phone over **HTTPS** (GPS, Wake Lock and the service worker are all blocked on plain `http://<laptop-ip>`). Either deploy (step 4), or tunnel the production build from your laptop:
   ```bash
   brew install cloudflared
   cd apps/web && npm run build && npm run preview      # serves on :4173, leave it running
   cloudflared tunnel --url http://localhost:4173       # second terminal; prints https://<random>.trycloudflare.com
   ```
   The URL is public while the tunnel runs (no account needed); close both commands when done. Walk mode works without signing in, so the API is not needed.
2. *Walk live → Start walk*. Walk 10 minutes and note:
   - does the footer say **screen lock held**? (Wake Lock support)
   - lock the screen for 2 minutes, unlock: did the track keep recording? (expected: **no**)
   - switch to another app for 2 minutes: same question
   - battery % used over 30 minutes of walk mode
3. Do it in the browser **and** as an installed PWA (*Add to Home Screen*). They can differ.
4. Write the results into `docs/adr/0002-web-first.md` under *Revisit trigger*. If walk mode is impractical, that is the evidence for the iOS client (a stretch item). Write a new ADR that supersedes 0002.

## 3. Self-test or field-test, then fill in the product metrics

- **Self-test (minimum):** use Xplore for a week of your own walks and record activation (did you unlock a zone on day 1?), new cells per week and whether you kept opening it. Label it "n = 1, the developer" in `docs/PRD.md` and the README.
- **Field test (if you can find testers):** the survey in `docs/survey.md` and the plan §7 metrics. Get consent, store only cells (that's already how the server works), delete on request.
- **If neither happens:** write **"not measured"** next to each product metric in `docs/PRD.md` §4 and the README. Do not estimate.

## 4. Deploy (accounts, environment variables, secrets)

Nothing has been deployed and no accounts were created.

1. **Web (static):** Vercel, Netlify or Cloudflare Pages, with root directory `apps/web`. Not GitHub Pages: it serves a project repo under `/<repo>/`, and the app loads `/sw.js`, `/content.json` and the tiles from the site root. Build command `npm run build`, output `apps/web/dist`. Set `VITE_API_URL` to the API's public URL. The PMTiles file is served as a static asset and the host must support HTTP range requests (all of these do).
2. **API + DB:** a host that runs a Docker image plus managed Postgres **with PostGIS** (for example Render, Railway, Fly.io + a PostGIS add-on, or Supabase/Neon for the DB, where PostGIS is available as an extension). Check current free tiers when you get there, because they change often.
3. Environment variables for the API. Set them in the host's secret settings, never in the repo:
   - `XPLORE_DATABASE_URL` = `postgresql+asyncpg://USER:PASSWORD@HOST:5432/DB`. From a Neon-style string: use the **direct** (not pooled) host, change `postgresql://` to `postgresql+asyncpg://`, and replace `?sslmode=require&channel_binding=require` with `?ssl=require` (asyncpg rejects `sslmode`). From Supabase: use the **Session pooler** string (port 5432, user `postgres.<ref>`); the direct host is IPv6-only and the transaction pooler (6543) breaks asyncpg's prepared statements.
   - `XPLORE_JWT_SECRET` = output of `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `XPLORE_CORS_ORIGINS` = your web URL, for example `https://xplore.example.app`
4. The container runs `alembic upgrade head` on start, then seeds zones and quests from `data/`.
5. Add rate limiting at the host or reverse proxy before sharing the link widely (see `docs/privacy.md`).
6. Put the live link at the top of `README.md` and in the GitHub repo's About box.

## 5. Push the commits and the `v1.0-javafx` tag (only when you say so)

Everything is committed locally on `main`. Nothing has been pushed. When you're ready:

```bash
git push origin main
```

```bash
git push origin v1.0-javafx
```

CI (`.github/workflows/ci.yml`) runs on the first push. The workflow has never run on GitHub, so watch the first run. Before pushing you may want to squash or reword commits. Ask and I'll prepare it.

## 6. Small follow-ups worth doing

- Tell Arnav Chauhan (v1 co-author) that v2 replaces the code on `main`. v1 stays at the `v1.0-javafx` tag.
- Robber's Cave, Tapkeshwar and Maldevta exist in OSM only as points. Drawing their areas in OSM (https://www.openstreetmap.org/edit) and re-running `data/zones/fetch_zones.py` would add them as real zones, and would be a real OSM contribution.
