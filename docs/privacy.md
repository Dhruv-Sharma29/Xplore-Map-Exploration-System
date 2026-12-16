# Privacy and threat model

Location history is sensitive. It shows where someone lives, studies and sleeps. Xplore is designed to keep as little of it as possible.

## What is stored

| Data | Where | How long | Why |
|---|---|---|---|
| Explored H3 cells (res 10, ~15,000 m² each) + first-seen time | Server (`explored_cells`) | Until you delete your account | Progress and fog. A set of blocks, not a path. |
| Raw GPS fixes (time, lat/lon, accuracy) | Server (`raw_points`) | **7 days**, deleted on the next ingest after that | Filter context across uploads and debugging. |
| Check-ins (zone, start time, dwell) | Server (`checkins`) | Until account deletion | Quests. |
| Batch ids, point counts | Server (`location_batches`) | Until account deletion | Idempotent uploads. |
| Quest progress | Server (`quest_progress`) | Until account deletion | Quests and badges. |
| Email + password hash | Server (`user`, via FastAPI-Users) | Until account deletion | Sign-in. |
| Queued fixes | Your device (IndexedDB) | Until uploaded | Offline use. |
| Replayed GPX files | Your browser only | Never uploaded | Replay runs entirely client-side. |

Cells are coarse, but a set of cells with first-seen times can still suggest a home or campus. That is why cells are never shown to anyone but their owner, and why there is no social feature.

## Your controls

- `GET /me/export` (the "Export my data" button) returns everything above as JSON.
- `DELETE /me` (the "Delete account" button) deletes the account. Every table above cascades from the user row in the database (`ON DELETE CASCADE`), and an integration test checks that cells and raw points are gone afterwards.
- You can use replay and live walks without an account. Nothing leaves the device then.

## Threat model

| Threat | Mitigation | What's left |
|---|---|---|
| **GPS spoofing** (fake location to unlock zones) | The speed and accuracy gates reject impossible jumps. | **Can't be prevented in a web client.** The browser reports whatever location the OS or a spoofing extension gives it. The filters only discourage casual cheating. With no leaderboards or rewards of value, the incentive to cheat is low. |
| Replayed or duplicated uploads | `batch_id` is claimed once. Repeats are no-ops, and another user's id gets 409. | A client can still invent fresh batches of fake points (same as spoofing). |
| Oversized or malformed uploads | Pydantic validation: ≤ 5,000 points, lat/lon ranges, non-negative accuracy, timestamps ≤ now + 5 min. | No rate limiting yet. Add it at the reverse proxy before a public deploy. |
| Malicious GPX (XML entity attacks) | Server parsing uses stdlib expat, which doesn't resolve external entities and limits expansion (there's a test). Browser parsing uses `DOMParser`. | Callers should cap file size. |
| Stolen database | Only coarse cells long term. Raw fixes live ≤ 7 days. Passwords are hashed by FastAPI-Users (bcrypt/argon2 via pwdlib). | Up to 7 days of raw fixes per active user are exposed. |
| Stolen token | JWT lifetime is 7 days. Signing secret comes from the environment, never the repo. | No server-side token revocation (stateless JWT). Logout is client-side. |
| Secrets in the repo | `.env` files are gitignored, and `infra/.env.example` holds placeholders only. Settings refuse to start without a 32+ character `XPLORE_JWT_SECRET`. | CI uses a throwaway Postgres password for its service container. |

## Sample data

Every trace in `data/traces/` today is **synthetic**: real OSM routes with simulated noise, and no person's movement. When real recordings are added (`docs/TODO-OWNER.md`), trim the first and last ~300 m of each trace before committing, so they don't reveal where the recorder lives.
