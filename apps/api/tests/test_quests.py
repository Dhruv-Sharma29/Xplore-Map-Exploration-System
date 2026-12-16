from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from xplore.content import load_content
from xplore.geo.cells import explore_cells
from xplore.geo.checkins import detect_checkins
from xplore.geo.gpx import parse_gpx
from xplore.geo.pipeline import accepted_fixes
from xplore.geo.zones import coverage
from xplore.quests import initial_state, run, step, validate

DATA = Path(__file__).resolve().parents[3] / "data"
IST = ZoneInfo("Asia/Kolkata")


def ck(zone: str, start: float, dwell: float = 90) -> dict:
    return {"type": "checkin", "zone": zone, "start": start, "dwell_s": dwell}


def ist(h: int, m: int = 0) -> float:
    return datetime(2026, 12, 16, h, m, tzinfo=IST).timestamp()


CHECKIN = {
    "id": "q",
    "title": "Q",
    "rules": [{"type": "checkin", "zone": "a", "dwell_s": 60}],
    "reward": {"badge": "b"},
}
COVER = {"id": "c", "title": "C", "rules": [{"type": "zone_coverage", "zone": "a", "min": 0.5}]}
SEQ = {
    "id": "s",
    "title": "S",
    "rules": [{"type": "sequence", "zones": ["a", "b", "c"], "within_s": 600}],
}
WINDOW = {
    "id": "w",
    "title": "W",
    "rules": [{"type": "time_window", "zone": "a", "start": "05:30", "end": "08:00"}],
}
MULTI = {
    "id": "m",
    "title": "M",
    "rules": [
        {"type": "checkin", "zone": "a"},
        {"type": "zone_coverage", "zone": "b", "min": 0.3},
        {"type": "checkin", "zone": "c", "dwell_s": 120},
    ],
}


# ---------- rules ----------


def test_checkin_rule_needs_zone_and_dwell() -> None:
    assert not run(CHECKIN, [ck("b", 0), ck("a", 0, dwell=30)])[0]["completed"]
    state, out = run(CHECKIN, [ck("a", 0, dwell=60)])
    assert state["completed"]
    assert out[-1] == {"type": "quest_completed", "quest": "q", "reward": {"badge": "b"}}


def test_zone_coverage_rule() -> None:
    assert not run(COVER, [{"type": "coverage", "zones": {"a": 0.49}}])[0]["completed"]
    assert run(COVER, [{"type": "coverage", "zones": {"a": 0.5}}])[0]["completed"]
    assert not run(COVER, [{"type": "coverage", "zones": {}}])[0]["completed"]


def test_sequence_in_order_within_time() -> None:
    assert run(SEQ, [ck("a", 0), ck("b", 100), ck("c", 200)])[0]["completed"]
    assert not run(SEQ, [ck("b", 0), ck("a", 100), ck("c", 200)])[0]["completed"]  # out of order
    assert not run(SEQ, [ck("a", 0), ck("b", 100), ck("c", 700)])[0]["completed"]  # too slow
    # a late restart at the first zone gets a fresh time budget
    assert run(SEQ, [ck("a", 0), ck("b", 100), ck("a", 650), ck("b", 700), ck("c", 800)])[0][
        "completed"
    ]


def test_sequence_ignores_events_before_its_start() -> None:
    assert not run(SEQ, [ck("a", 500), ck("b", 100), ck("c", 600)])[0]["completed"]


def test_time_window_uses_ist() -> None:
    assert run(WINDOW, [ck("a", ist(6, 15))])[0]["completed"]
    assert not run(WINDOW, [ck("a", ist(8, 30))])[0]["completed"]
    assert not run(WINDOW, [ck("b", ist(6, 15))])[0]["completed"]


def test_multi_rule_quest_emits_rule_events_then_completion() -> None:
    state, out = run(MULTI, [ck("a", 0), {"type": "coverage", "zones": {"b": 0.4}}])
    assert state["done"] == [True, True, False] and not state["completed"]
    assert [e["type"] for e in out] == ["rule_done", "rule_done"]
    state, out = step(MULTI, state, ck("c", 50, dwell=130))
    assert state["completed"] and [e["type"] for e in out] == ["rule_done", "quest_completed"]
    assert step(MULTI, state, ck("a", 99)) == (state, [])


# ---------- properties ----------

zones = st.sampled_from(["a", "b", "c", "d"])
events = st.lists(
    st.one_of(
        st.builds(ck, zones, st.floats(0, 5000), st.floats(0, 400)),
        st.builds(lambda z, f: {"type": "coverage", "zones": {z: f}}, zones, st.floats(0, 1)),
    ),
    max_size=25,
)
quests = st.sampled_from([CHECKIN, COVER, SEQ, WINDOW, MULTI])


@given(quests, events)
def test_progress_never_goes_backwards(quest: dict, evs: list[dict]) -> None:
    state = initial_state(quest)
    for e in evs:
        new, _ = step(quest, state, e)
        assert all(n or not o for n, o in zip(new["done"], state["done"], strict=True))
        assert new["completed"] or not state["completed"]
        state = new


@given(quests, events)
def test_completion_emitted_exactly_once_and_matches_state(quest: dict, evs: list[dict]) -> None:
    state, out = run(quest, evs + evs)  # replaying the same events again changes nothing
    completions = [e for e in out if e["type"] == "quest_completed"]
    assert len(completions) == (1 if state["completed"] else 0)


@given(st.sampled_from([CHECKIN, COVER, MULTI]), events, st.randoms())
def test_order_does_not_matter_without_sequences(quest: dict, evs: list[dict], rnd) -> None:  # type: ignore[no-untyped-def]
    shuffled = evs[:]
    rnd.shuffle(shuffled)
    assert run(quest, evs)[0]["completed"] == run(quest, shuffled)[0]["completed"]


@given(quests, events)
def test_step_does_not_mutate_its_input(quest: dict, evs: list[dict]) -> None:
    state = initial_state(quest)
    for e in evs:
        snapshot = repr(state)
        new, _ = step(quest, state, e)
        assert repr(state) == snapshot
        state = new


# ---------- content ----------


def test_bundled_quests_are_valid() -> None:
    c = load_content(DATA)
    assert len(c.quests) >= 10
    for q in c.quests.values():
        validate(q, set(c.zones))
        assert q.get("reward", {}).get("badge")
    used = {r["type"] for q in c.quests.values() for r in q["rules"]}
    assert used == {"checkin", "zone_coverage", "sequence", "time_window"}


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "x", "rules": [{"type": "checkin", "zone": "fri"}]},
        {"id": "x", "title": "x", "rules": []},
        {"id": "x", "title": "x", "rules": [{"type": "teleport", "zone": "fri"}]},
        {"id": "x", "title": "x", "rules": [{"type": "checkin", "zone": "atlantis"}]},
        {"id": "x", "title": "x", "rules": [{"type": "sequence", "zones": ["fri"]}]},
    ],
)
def test_validate_rejects_bad_quests(bad: dict) -> None:
    with pytest.raises(ValueError):
        validate(bad, {"fri"})


# ---------- replayed traces (synthetic) ----------


def replay_events(name: str) -> list[dict]:
    """Run a bundled synthetic trace through the real pipeline and turn it into quest events."""
    c = load_content(DATA)
    gpx = next(DATA.glob(f"traces/*/{name}.gpx"))
    mode = "ride" if "_ride_" in name else "walk"
    ok = accepted_fixes(parse_gpx(gpx.read_text()), mode)
    evs = [
        ck(slug, k.start, k.dwell_s)
        for slug, area in c.checkin_areas.items()
        for k in detect_checkins(ok, area)
    ]
    evs.sort(key=lambda e: e["start"])
    cells = explore_cells(ok)
    evs.append(
        {"type": "coverage", "zones": {s: coverage(zc, cells) for s, zc in c.zone_cells.items()}}
    )
    return evs


def completed_on(name: str) -> set[str]:
    c = load_content(DATA)
    evs = replay_events(name)
    return {qid for qid, q in c.quests.items() if run(q, evs)[0]["completed"]}


def test_quests_complete_on_replayed_synthetic_traces() -> None:
    # Expected from how each synthetic scenario was designed (stops, routes), not tuned to fit.
    assert "bazaar-run" in completed_on("synthetic_walk_railway_paltan")  # station -> bazaar
    assert "clock-tower" in completed_on("synthetic_walk_paradeground_clocktower")  # 120 s stop
    assert "fri-checkin" in completed_on("synthetic_walk_fri_doonschool")  # 240 s stop at FRI
    # riding past ISBT and the Clock Tower without stopping completes no check-in quest
    assert completed_on("synthetic_ride_isbt_clocktower") & {"transit-hubs", "clock-tower"} == set()
