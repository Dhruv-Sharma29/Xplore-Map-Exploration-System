# Competitor teardown (desk research)

Date: 2026-12-16
Method: app store listings, project pages and reviews read online. **I haven't used any of these apps yet.** The "Hands-on" section at the end is still to do. Prices and features change, so re-check before quoting them in the README.

---

## At a glance

| App | Platform | Price | Where data lives | Sync | Track correction | Notes |
|---|---|---|---|---|---|---|
| **Fog of World** (Ollix) | iPhone, iPad | US$30 one-time (US store) | On device, no account | Manual, to the user's iCloud / Dropbox / OneDrive | Manual Track Editor | Since 2012. 4.8★ from ~3.2K ratings (US). Records in the background |
| **FogMap** (JiSvis) | iPhone | Free + IAP | On device, no account | None found | Not stated | Grid-based fog. Low-power background mode when stationary. Too few ratings to judge |
| **FOWIRL** | iPhone | Free | On device | None found | Not stated | 2 ratings. One review says it only tracks while the app is open |
| **TerraLumen** | iPhone (iOS 26+) | Not checked | ~30 m cells, not full tracks | Private iCloud | Not stated | Closest to v2's "store cells, not tracks" idea |
| **Foggy Maps** | Android (F-Droid) | Free, AGPL-3.0 | Local SQLite | None | Fog radius scales with reported GPS accuracy | Open source |
| **CityStrides** | Web | Freemium | Server | Account | n/a (imports runs) | "Run every street". Imports from activity trackers. Uses OSM streets |
| **Wandrer** | Web | Freemium | Server | Account | n/a (imports rides) | "Ride every road". Imports from Strava. Uses OSM |

## What the reviews and listings say

- **Battery.** Fog of World's own listing warns that background GPS can drain the battery a lot, and reviews repeat this.
- **Fixing bad tracks is manual and awkward.** Fog of World has a Track Editor (recent release notes mention Apple Pencil editing). Even so, a review says unwanted tracks are hard to remove and asks for more ways to fix them. The tool exists, but correcting bad data is still the user's job.
- **Device-bound data.** Fog of World has no account. One user who restored their phone found their data tied to the device and had to recover it from cloud storage or a backup.
- **Features have stayed the same.** One long-time Fog of World reviewer says the feature set has barely changed in years. People asking for an eraser and a "time machine" view show up in reviews.
- **Background reliability is uneven.** The FOWIRL review reports tracking only while the app is open, even with "Always" location permission.

## What this means for Xplore's positioning

1. **Fog of war isn't the product.** There are at least five iPhone apps and an open-source Android app. Building one is table stakes, not a pitch.
2. **"Store cells, not raw tracks" isn't unique either.** TerraLumen claims coarse 30 m cells. Keep it as good privacy practice, but don't call it a novelty.
3. **Automatic noise handling is still a defensible angle, but only with numbers.** Competitors leave bad fixes for the user to clean up by hand. If the filtered pipeline cuts false reveals by a measured amount (plan §7), that is a real difference. Without the ablation it's just a claim.
4. **Nobody here does local content.** None of the fog apps has city-specific zones or quests. Whether Dehradun students actually *want* that is the question the interviews have to answer (PRD §2–3).
5. **There's an Android gap.** Every polished fog app found is iPhone-only. The only Android option is an F-Droid open-source app. If the target students mostly use Android (ask in interviews, don't assume), a web PWA reaches them and these apps don't.
6. **Account sync is a trade-off, not just a feature.** It fixes the "lost data on a new phone" problem, but it means Xplore holds location-derived data on a server, which the on-device apps avoid on purpose. That makes the privacy design (plan §5.5) a requirement, not a nice extra.
7. **CityStrides and Wandrer show another model.** They import activities after the fact instead of tracking live, which sidesteps browser background limits entirely. Worth noting as an alternative in ADR-0002.

## Hands-on (to do yourself)

Install Fog of World (or FogMap if you don't want to pay) and one Android option. Use each for one real walk or ride and note:

- [ ] Time from install to first fog cleared
- [ ] Battery % used over 30 minutes
- [ ] Did GPS jumps reveal places you never went? How hard were they to fix?
- [ ] What would make a new student in Dehradun open it a second time?

## Sources

- Fog of World, App Store (US): https://apps.apple.com/us/app/fog-of-world/id505367096
- FogMap, App Store: https://apps.apple.com/app/id6783168020
- FOWIRL, App Store: https://apps.apple.com/app/id6742189650 · ratings via https://chrome-stats.com/d/id6742189650
- TerraLumen, App Store: https://apps.apple.com/app/id6795279495
- Foggy Maps, F-Droid: https://f-droid.org/packages/ca.asmat.foggymaps/
- CityStrides overview: https://runningwithrock.com/city-strides/ · https://alternativeto.net/software/citystrides/about
- Wandrer: https://wandrer.earth/ · https://dcrainmaker.com/2020/12/reviews-wandrer-tracks.html
