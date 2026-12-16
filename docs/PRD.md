# Xplore v2: Product Requirements (draft)

Last updated: 2026-12-16

**Status: assumption-based.** No user interviews have been done. Everything below comes from desk research (secondary evidence, table S) and is written as an *assumption to validate*, not a finding. Each assumption names how it gets validated: the anonymous survey (`docs/survey.md`) if any responses come in, otherwise the developer's own recorded walks and the Phase 5 field test.

Don't present any of this as user research in the README or case study. Call it "desk research and assumptions" there.

---

## Evidence

### S: Secondary evidence (desk research)

| # | Source | What it shows | Strength |
|---|---|---|---|
| S1 | Down To Earth, "How India moves" (Varsha Singh, 20 May 2025), citing Uttarakhand Transport Corporation data as of April 2025 | ~1.05M registered vehicles in Dehradun, of which 709,035 are two-wheelers (~67%, my arithmetic). Public transport is 2.26% of registered vehicles. Jams cluster at Ghantaghar (Clock Tower) and Rajpur Road | Medium. Registered vehicles are not students' trips, but they point clearly towards two-wheelers |
| S2 | UPES student blog: places for students to hang out in Dehradun | Universities publish "where to go" guides for their students: FRI, Robber's Cave, Sahastradhara, Maldevta, Tapkeshwar, Lachhiwala, cafés | Weak. It shows information is available, not how students use it |
| S3 | Tripoto community thread: a first-time visitor asking for a Dehradun plan | First-timers ask strangers online. Replies point to Paltan Bazaar, Rajpur Road food spots, Mussoorie | Weak. One thread, from a tourist, not a student |
| S4 | Scooty rental listings (Thrillophilia and local blogs) | Name hostel and PG students as typical renters. Need a licence, ID and deposit | Weak. Promotional |
| S5 | Tourism guides (Uttarakhand Tourism, Wanderlog) | The same landmarks come up every time: FRI, Robber's Cave, Sahastradhara, Clock Tower, Paltan Bazaar, Mindrolling Monastery | Medium for choosing zones, says nothing about demand |
| S6 | `docs/teardown.md` | Fog apps are iPhone-only, fixing bad tracks is manual, no local content | Medium. Desk research, no hands-on yet |

Sources:
- S1: https://www.downtoearth.org.in/air/how-india-moves-rise-in-privately-owned-vehicles-poor-public-transport-and-air-pollution-cook-up-perfect-recipe-for-a-mobility-crisis-in-dehradun
- S2: https://upes.ac.in/blog/life-at-campus/best-places-for-students-to-hangout-in-dehradun
- S3: https://www.tripoto.com/community/hi-i-am-planning-a-solo-trip-to-dehradun-can-you-guys-help-me-with-it-its-my-first-time
- S4: https://thrillophilia.com/tours/scooty-rental-in-dehradun
- S5: https://uttarakhandtourism.gov.in/destination/dehradun · https://wanderlog.com/explore/830/dehradun

### P: Primary evidence

None yet. If survey responses come in, summarise them here (counts only, no names).

---

## 1. Who is the user?

**Assumption A1:** first- and second-year students who moved to Dehradun for college, and who still haven't seen much of the city beyond campus and a few known spots.

- Basis: the plan's hypothesis. S2 shows colleges think new students need "where to go" guidance.
- Not for: tourists on a 2-day trip (a travel guide already serves them), or locals who already know the city.
- Validate by: survey Q1 and Q5. If no responses come in, this stays an assumption and the README says so.

## 2. What do they do now?

**Assumption A2:** they find places through seniors and friends, Google Maps, Instagram/YouTube, and college blogs or groups. Nothing tracks what they have or haven't seen.

- Basis: S2, S3 (supply of recommendations). No direct evidence of behaviour.
- Why open Xplore instead: it shows how much of the city you've actually seen and gives you a next place to go, which a list of recommendations doesn't.
- Validate by: survey Q4.

## 3. Why is v2 better than Fog of World (and similar) for them?

Desk research (S6, details in `docs/teardown.md`):

- **Competitor pain points:** background GPS drains the battery; fixing bad tracks is manual (Fog of World has a Track Editor, but a review says unwanted tracks are hard to remove); data is tied to the device with no account; every polished fog app found is iPhone-only.
- **Not a differentiator:** fog of war itself (5+ apps), storing cells instead of tracks (TerraLumen already does ~30 m cells), a manual eraser (Fog of World has one).
- **Candidate differentiators:**
  1. **Automatic noise filtering with measured results.** This is the strongest one, because it doesn't depend on user research: the plan §7 ablation on your own recorded walks proves or disproves it.
  2. **Dehradun-specific zones and quests.** No fog app has local content. Demand is unproven (A2).
  3. **Works on Android through the browser.** Only matters if the target users mostly use Android (survey Q2).
  4. **Account sync across devices.** A trade-off: it means holding location-derived data on a server.

**Consequence:** with no user research, the defensible pitch is the technical one (differentiator 1). Local quests stay in scope but are presented as a hypothesis, not a validated need.

## 4. What does success look like?

**Technical (primary, because it can be measured without other people):**

| Metric | Definition | Target |
|---|---|---|
| False reveal | Explored area outside a 30 m buffer of the true route, filtered vs naive pipeline | ≥ 50% reduction |
| Missed reveal | True-route cells not revealed, filtered vs naive | ≤ 10% recall loss |
| Drive-by check-ins | Check-ins triggered while passing at speed | 0 |

Measured on your own recorded walks and rides, with tuning and held-out traces kept separate (plan §7).

**Product (only if testers can be found, otherwise reported as "not measured"):**

| Metric | Definition | Target |
|---|---|---|
| Activation | % of testers who unlock ≥ 1 zone on day 1 | TBD |
| Exploration | Median new H3 cells per tester per week | TBD |
| D7 retention | % still opening the app after 7 days | TBD |

## 5. Walking or driving?

**Assumption A5:** many students get around by two-wheeler (own or rented), and walk within campus and dense areas like Paltan Bazaar.

- Basis: S1 (two-wheelers are about two-thirds of registered vehicles; public transport is minimal), S4 (rentals aimed at students).
- Consequence for the speed filter: support **both modes** with a mode switch. Walking ~12 km/h, two-wheeler ~60 km/h (plan §5.1).
- Consequence for check-ins: require a dwell (≥ 60 s) so riding past doesn't count, whatever the mode.
- Consequence for evaluation: record some traces on foot and some on a two-wheeler (as a passenger, or with the phone mounted), and report each mode separately.
- Validate by: survey Q3, and your own traces.

---

## Scope

- **MVP:** auth, real Dehradun map, live GPS with H3 fog, exploration %, 15–20 polygon zones (S5 gives the candidate list), noise-robust check-ins with walk/ride modes, server-side progress, replay mode
- **v1.1:** YAML quest engine, badges, history slider, erase bad fixes, offline queue
- **Out of scope:** real-time multiplayer, payments, ads, native Android

## Risks from skipping user research

- **The Phase 5 field test needs 10–15 testers.** If you can't find any, Phase 5 shrinks to self-testing, and the case study leads with the technical evaluation instead of product metrics. The plan §9 says the MVP with replay and ablation numbers is already portfolio-grade, so this is a reduced outcome, not a failure.
- **Building features nobody wants** (quests in particular). Mitigation: build quests only after the MVP, and keep them small.

## Open questions

- Do target students mostly use Android? (survey Q2)
- Would students keep the screen on during a walk (needed for web tracking), or would after-the-fact import (the CityStrides / Wandrer model) suit them better?
