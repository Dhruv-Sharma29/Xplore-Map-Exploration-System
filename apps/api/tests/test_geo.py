import h3
import pytest
from conftest import ORIGIN, offset, straight_walk
from hypothesis import given, settings
from hypothesis import strategies as st
from shapely.geometry import Point, box

from xplore.geo.cells import cell_area_m2, cell_of, explore_cells
from xplore.geo.checkins import detect_checkins, naive_checkins
from xplore.geo.filters import (
    REANCHOR_AFTER,
    accuracy_filter,
    implied_speed,
    smooth,
    speed_filter,
)
from xplore.geo.fix import Fix, distance_m, haversine_m
from xplore.geo.gpx import parse_gpx, to_gpx
from xplore.geo.pipeline import accepted_fixes, filtered_cells, naive_cells
from xplore.geo.zones import buffer_m, checkin_area, coverage, zone_cells, zone_from_feature

# ---------- distance ----------


def test_haversine_known_distance() -> None:
    # 1 degree of latitude is ~111.2 km
    assert haversine_m(30, 78, 31, 78) == pytest.approx(111_195, rel=1e-3)


@given(st.floats(29, 31), st.floats(77, 79), st.floats(29, 31), st.floats(77, 79))
def test_haversine_symmetric_nonnegative(a: float, b: float, c: float, d: float) -> None:
    assert haversine_m(a, b, c, d) == pytest.approx(haversine_m(c, d, a, b))
    assert haversine_m(a, b, c, d) >= 0
    assert haversine_m(a, b, a, b) == 0


# ---------- GPX ----------

GPX11 = """<?xml version="1.0"?>
<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>
<trkpt lat="30.3243" lon="78.0419"><time>2026-12-16T05:00:10Z</time><hdop>2</hdop></trkpt>
<trkpt lat="30.3244" lon="78.0420"><time>2026-12-16T05:00:00Z</time></trkpt>
<trkpt lat="30.3245" lon="78.0421"></trkpt>
</trkseg></trk></gpx>"""

GPX10 = """<gpx version="1.0" xmlns="http://www.topografix.com/GPX/1/0"><trk><trkseg>
<trkpt lat="1" lon="2"><time>2026-12-16T05:00:00+05:30</time></trkpt></trkseg></trk></gpx>"""


def test_parse_gpx11_sorts_skips_untimed_and_maps_hdop() -> None:
    fixes = parse_gpx(GPX11)
    assert len(fixes) == 2
    assert fixes[0].t < fixes[1].t
    assert fixes[0].accuracy_m is None
    assert fixes[1].accuracy_m == 10.0


def test_parse_gpx10_timezone() -> None:
    (f,) = parse_gpx(GPX10.encode())
    assert (f.lat, f.lon) == (1.0, 2.0)
    (utc,) = parse_gpx(GPX10.replace("2026-12-16T05:00:00+05:30", "2026-12-15T23:30:00Z"))
    assert f.t == utc.t


def test_gpx_roundtrip() -> None:
    fixes = straight_walk(4) + [Fix(1_700_000_100, 30.33, 78.05, None)]
    back = parse_gpx(to_gpx(fixes))
    assert len(back) == len(fixes)
    for a, b in zip(fixes, back, strict=True):
        assert a.t == b.t
        assert distance_m(a, b) < 0.05
        assert (a.accuracy_m is None) == (b.accuracy_m is None)


def test_parse_gpx_rejects_external_entities() -> None:
    evil = """<?xml version="1.0"?><!DOCTYPE gpx [<!ENTITY x SYSTEM "file:///etc/passwd">]>
    <gpx><trk><trkseg><trkpt lat="1" lon="2"><time>2026-01-01T00:00:00Z</time>
    <name>&x;</name></trkpt></trkseg></trk></gpx>"""
    try:
        fixes = parse_gpx(evil)
    except Exception:
        return  # refusing is fine
    assert all("root" not in str(f) for f in fixes)


# ---------- filters ----------


def test_accuracy_filter() -> None:
    fixes = [Fix(0, 0, 0, 10), Fix(1, 0, 0, 50), Fix(2, 0, 0, None)]
    assert accuracy_filter(fixes, 40) == [fixes[0], fixes[2]]


def test_speed_filter_drops_teleport() -> None:
    walk = straight_walk(10)
    jump_lat, jump_lon = offset(*ORIGIN, 500, 0)
    bad = Fix(walk[4].t + 1, jump_lat, jump_lon, 5)
    fixes = walk[:5] + [bad] + walk[5:]
    assert speed_filter(fixes, "walk") == walk


def test_speed_filter_mode_matters() -> None:
    fast = straight_walk(10, step_m=50, dt=5)  # 36 km/h
    assert len(speed_filter(fast, "walk")) < len(fast)
    assert speed_filter(fast, "ride") == fast


def test_speed_filter_drops_non_increasing_time() -> None:
    a, b = straight_walk(2)
    assert speed_filter([a, a, b]) == [a, b]


def test_speed_filter_reanchors_after_bad_first_fix() -> None:
    walk = straight_walk(20)
    lat, lon = offset(*ORIGIN, 2000, 0)
    bad_first = Fix(walk[0].t - 5, lat, lon, 5)
    kept = speed_filter([bad_first] + walk)
    assert kept[0] == bad_first
    assert kept[1:] == walk[REANCHOR_AFTER:]


def test_speed_filter_uses_anchor() -> None:
    walk = straight_walk(5)
    lat, lon = offset(*ORIGIN, 3000, 0)
    far_anchor = Fix(walk[0].t - 5, lat, lon, 5)
    assert len(speed_filter(walk, anchor=far_anchor)) < len(walk)
    assert speed_filter(walk[1:], anchor=walk[0]) == walk[1:]


@given(st.lists(st.tuples(st.floats(-200, 200), st.floats(-200, 200)), min_size=2, max_size=40))
def test_speed_filter_output_obeys_limit(offsets: list[tuple[float, float]]) -> None:
    fixes = [Fix(i * 5.0, *offset(*ORIGIN, n, e), 5) for i, (n, e) in enumerate(offsets)]
    kept = speed_filter(fixes, "walk")
    assert kept and kept[0] == fixes[0]
    assert all(a.t < b.t for a, b in zip(kept, kept[1:], strict=False))


def test_smooth() -> None:
    walk = straight_walk(5)
    assert smooth(walk, 1) == walk
    assert smooth(walk[:2], 3) == walk[:2]
    s = smooth(walk, 3)
    assert len(s) == 5 and s[2].lon == pytest.approx(walk[2].lon)


# ---------- cells ----------


def test_gap_fill_bounded() -> None:
    a = Fix(0, *ORIGIN, 5)
    near = Fix(30, *offset(*ORIGIN, 0, 240), 5)
    far = Fix(30, *offset(*ORIGIN, 0, 600), 5)
    slow = Fix(120, *offset(*ORIGIN, 0, 240), 5)
    # res 11 cells are ~50 m across, so a filled 240 m gap spans several cells
    assert len(explore_cells([a, near], res=11)) > 3  # filled
    assert len(explore_cells([a, far], res=11)) == 2  # too far: endpoints only
    assert len(explore_cells([a, slow], res=11)) == 2  # too slow: endpoints only


def test_min_hits_requires_repeat_for_isolated_fix() -> None:
    lone = Fix(0, *ORIGIN, 5)
    assert explore_cells([lone], min_hits=2) == set()
    assert explore_cells([lone, Fix(500, *ORIGIN, 5)], min_hits=2) == {cell_of(lone, 10)}


def test_cell_area() -> None:
    assert 14_000 < cell_area_m2(10) < 16_000


@settings(max_examples=50)
@given(
    st.lists(
        st.tuples(st.floats(-300, 300), st.floats(-300, 300), st.floats(1, 90)),
        min_size=1,
        max_size=30,
    )
)
def test_bounded_fill_subset_of_naive(steps: list[tuple[float, float, float]]) -> None:
    t, fixes = 0.0, []
    for n, e, dt in steps:
        t += dt
        fixes.append(Fix(t, *offset(*ORIGIN, n, e), 5))
    bounded = explore_cells(fixes)
    assert {cell_of(f, 10) for f in fixes} <= bounded <= naive_cells(fixes)


# ---------- pipeline ----------


def test_filtered_ignores_jump_naive_does_not() -> None:
    walk = straight_walk(30)
    lat, lon = offset(*ORIGIN, 800, 0)
    fixes = walk[:15] + [Fix(walk[14].t + 2, lat, lon, 8)] + walk[15:]
    assert len(naive_cells(fixes)) > len(filtered_cells(fixes)) + 5
    assert filtered_cells(fixes) == filtered_cells(walk)


def test_filtered_res11_needs_two_hits_by_default() -> None:
    lone = [Fix(0, *ORIGIN, 5)]
    assert filtered_cells(lone, res=11) == set()
    assert len(filtered_cells(lone, res=10)) == 1


def test_accepted_fixes_chain() -> None:
    fixes = straight_walk(5) + [Fix(1_700_000_100, *ORIGIN, 99)]
    assert accepted_fixes(fixes, smooth_window=1) == straight_walk(5)
    assert [f.t for f in accepted_fixes(fixes)] == [f.t for f in straight_walk(5)]


# ---------- zones ----------

FEATURE = {
    "type": "Feature",
    "properties": {"slug": "test", "name": "Test", "osm_id": "way/1"},
    "geometry": box(78.04, 30.32, 78.05, 30.33).__geo_interface__,
}


def test_zone_from_feature_and_cells() -> None:
    z = zone_from_feature(FEATURE)
    assert (z.slug, z.osm_id) == ("test", "way/1")
    cells = zone_cells(z.geom)
    assert len(cells) > 50
    assert coverage(cells, set()) == 0
    assert coverage(cells, cells) == 1
    assert coverage(set(), cells) == 0


def test_tiny_zone_gets_one_cell() -> None:
    tiny = Point(78.0419, 30.3243).buffer(0.00005)
    (c,) = zone_cells(tiny)
    assert h3.int_to_str(c) == h3.latlng_to_cell(30.3243, 78.0419, 10)


# ---------- check-ins ----------

ZONE = Point(78.0419, 30.3243).buffer(0.002)  # ~200 m radius around the Clock Tower


def test_dwell_checkin() -> None:
    stay = [Fix(i * 10.0, *ORIGIN, 5) for i in range(10)]  # 90 s
    (c,) = detect_checkins(stay, ZONE)
    assert c.dwell_s == 90


def test_drive_by_is_not_a_checkin() -> None:
    ride = straight_walk(40, step_m=15, dt=1)  # 54 km/h straight through
    assert detect_checkins(ride, ZONE) == []
    assert len(naive_checkins(ride, ZONE)) == 1


def test_single_fix_or_short_stay_is_not_a_checkin() -> None:
    assert detect_checkins([Fix(0, *ORIGIN, 5)], ZONE) == []
    assert detect_checkins([Fix(0, *ORIGIN, 5), Fix(30, *ORIGIN, 5)], ZONE) == []


def test_long_silence_splits_visit() -> None:
    fixes = [Fix(0, *ORIGIN), Fix(70, *ORIGIN), Fix(400, *ORIGIN), Fix(470, *ORIGIN)]
    assert len(detect_checkins(fixes, ZONE)) == 2


def test_buffer_m_is_metric() -> None:
    pt = Point(78.0419, 30.3243)
    area_m2 = buffer_m(pt, 100).area * (111_320 * 0.8632) * 110_574
    assert area_m2 == pytest.approx(3.1416 * 100**2, rel=0.02)


def test_checkin_area_lets_tiny_zone_be_visited() -> None:
    tower = Point(78.0419, 30.3243).buffer(0.00003)  # ~3 m
    near = [Fix(i * 10.0, *offset(*ORIGIN, 12, 0), 5) for i in range(8)]
    assert detect_checkins(near, tower) == []
    assert len(detect_checkins(near, checkin_area(tower))) == 1


def test_riding_along_a_long_zone_is_not_a_checkin() -> None:
    corridor = box(78.03, 30.3238, 78.06, 30.3248)  # ~3 km long, ~100 m wide
    ride = straight_walk(150, step_m=10, dt=1)  # 36 km/h for 150 s inside
    assert detect_checkins(ride, corridor) == []
    stroll = straight_walk(40, step_m=2.5, dt=2)  # walking pace for 78 s
    assert len(detect_checkins(stroll, corridor)) == 1


def test_standing_still_jitter_is_not_speed() -> None:
    # 15 m apart in 2 s is 7.5 m/s, but both fixes say +-12 m: that's jitter, not motion
    a = Fix(0, *ORIGIN, 12)
    b = Fix(2, *offset(*ORIGIN, 15, 0), 12)
    assert implied_speed(a, b) < 2
    assert speed_filter([a, b]) == [a, b]
    assert implied_speed(Fix(0, *ORIGIN), Fix(2, *offset(*ORIGIN, 15, 0))) == pytest.approx(
        7.5, 0.01
    )
