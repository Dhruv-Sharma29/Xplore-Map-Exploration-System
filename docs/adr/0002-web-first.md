# ADR-0002: Build the web client first, native iOS later

- Status: Accepted (revisit after the Phase 3 phone test)
- Date: 2026-12-16

## Context

v1 was a JavaFX desktop app. Desktop apps can't read GPS, so v1 simulated movement along a typed route. That was its central weakness. v2 needs real location input.

Three options:

1. **Web PWA** (React + TypeScript, browser Geolocation API)
2. **Native iOS** (SwiftUI + MapKit + CoreLocation)
3. **Both at once**

Forces:

- **Reviewers have to be able to try it.** Most people evaluating a portfolio will spend under a minute and won't install anything. A link with a replay mode works for anyone, anywhere.
- **Background location.** Chrome and Safari drop position updates while a page is hidden, and Firefox changed to match them [1]. WebKit says it doesn't support keeping websites running in the background with the screen off on iOS [2]. A native iOS app can request background location properly. (These sources are bug trackers, not official docs, so the Phase 3 test below is still needed.)
- **Keeping the screen on is supported.** The Screen Wake Lock API works in Safari on iOS from 16.4 [3]. In home-screen web apps, WebKit bug comments report it working from iOS/iPadOS 18.4 [4]. Chrome on Android supports it too [3].
- **Competitors are iPhone-only.** Every polished fog-of-war app found is iPhone-only. The only Android option is an open-source F-Droid app (see `docs/teardown.md`). If the target students mostly use Android, a browser client reaches them and these apps don't. This is a hypothesis for the PRD interviews, not a fact yet.
- **Distribution cost.** Putting an iOS build in testers' hands through TestFlight needs a paid Apple Developer Program membership. The field-test group (Dehradun students) is likely to be mostly on Android.
- **Solo developer, 10–12 h a week.** Two clients at once would roughly halve the time left for the parts that make the project stand out (the GPS-noise pipeline and its evaluation).

## Decision

Build a **web PWA first**. The API is designed client-agnostic (JSON over HTTPS, batched location uploads), so a native iOS client can be added later without server changes.

For real walks the web client uses a screen-on "walk mode" with the Screen Wake Lock API, so updates keep flowing while the screen stays on.

## Consequences

Good:

- One link is enough to demo the project. Replay mode works even for someone outside Dehradun.
- Android and iOS testers use the same build.
- All the effort goes into one client plus the geo-core and eval harness.

Bad:

- Real walks need the screen on, which costs battery and is awkward. Competitor reviews already complain about battery drain.
- Background tracking isn't possible, so a walk with the phone in a pocket records nothing.
- GPS spoofing can't be prevented in a browser. The speed and accuracy filters only discourage casual cheating (see the threat model in the README, to be written).

## Revisit trigger

In Phase 3, walk the campus on your own phone (and one Android phone, if available) and record:

- whether location updates stop when the screen locks or the tab is backgrounded
- whether Wake Lock is supported and keeps updates flowing
- battery drain per 30 minutes of walk mode

If walk mode makes real use impractical, that is the evidence for building the iOS client (stretch phase), and this ADR is superseded by a new one that cites those measurements.

## Alternatives considered

- **Native iOS first:** handles background location properly and reuses SwiftUI experience. Rejected for now because it's harder for reviewers and Android testers to try, and TestFlight needs a paid membership.
- **Both at once:** rejected because of the time budget.
- **Keep JavaFX:** rejected because a desktop app can't read GPS.
- **Import after the fact instead of live tracking** (the CityStrides / Wandrer model: pull GPX from Strava, Google Fit or the phone's own recorder): avoids browser background limits entirely, but loses the live fog-lifting experience and depends on third-party APIs. Not chosen for the MVP. GPX upload already exists for replay mode, so this is the cheapest fallback if Phase 3 goes badly.

## References

1. Mozilla Bugzilla 1653549, "Site with geolocation API access granted can get location updates while in the background" (fixed in Firefox 92; the assignee's comment says this aligns with Chrome and Safari). https://bugzilla.mozilla.org/show_bug.cgi?id=1653549
2. WebKit Bugzilla 193946, "Add a mechanism to provide geolocation information in background" (comment 3, 2019; resolved LATER in 2025). https://bugs.webkit.org/show_bug.cgi?id=193946
3. caniuse: Screen Wake Lock API. https://caniuse.com/wake-lock
4. WebKit Bugzilla 254545: Wake Lock in Home Screen Web Apps (fixed; comments report it working from iOS 18.4). https://bugs.webkit.org/show_bug.cgi?id=254545
