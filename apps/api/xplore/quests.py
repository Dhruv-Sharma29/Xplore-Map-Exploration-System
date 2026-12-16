"""Quest engine: a pure function (quest, state, event) -> (state, emitted events).

No clock and no I/O: time comes from the events, so the same code runs on replays, in tests
and on the server (which is the authority for progress).

Events in:
  {"type": "checkin", "zone": slug, "start": t, "dwell_s": s}       # t = Unix seconds
  {"type": "coverage", "zones": {slug: fraction}}
Events out:
  {"type": "rule_done", "quest": id, "rule": i}
  {"type": "quest_completed", "quest": id, "reward": {...}}
"""

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

Quest = dict[str, Any]
State = dict[str, Any]
Event = dict[str, Any]

RULE_TYPES = {"checkin", "zone_coverage", "sequence", "time_window"}
DEFAULT_TZ = "Asia/Kolkata"


def validate(quest: Quest, zone_slugs: set[str]) -> None:
    """Raise ValueError if a quest definition is malformed or names an unknown zone."""
    for key in ("id", "title", "rules"):
        if key not in quest:
            raise ValueError(f"quest missing {key!r}")
    if not quest["rules"]:
        raise ValueError(f"{quest['id']}: no rules")
    for r in quest["rules"]:
        if r.get("type") not in RULE_TYPES:
            raise ValueError(f"{quest['id']}: unknown rule type {r.get('type')!r}")
        zones = r["zones"] if r["type"] == "sequence" else [r.get("zone")]
        unknown = [z for z in zones if z not in zone_slugs]
        if unknown:
            raise ValueError(f"{quest['id']}: unknown zone(s) {unknown}")
        if r["type"] == "sequence" and len(zones) < 2:
            raise ValueError(f"{quest['id']}: a sequence needs 2+ zones")


def initial_state(quest: Quest) -> State:
    return {"done": [False] * len(quest["rules"]), "seq": {}, "completed": False}


def _local_time(t: float, tz: str) -> time:
    return datetime.fromtimestamp(t, ZoneInfo(tz)).time()


def _rule_met(rule: dict[str, Any], i: int, state: State, event: Event) -> bool:
    kind = rule["type"]
    if kind == "zone_coverage":
        return bool(
            event["type"] == "coverage" and event["zones"].get(rule["zone"], 0.0) >= rule["min"]
        )
    if event["type"] != "checkin" or event.get("dwell_s", 0) < rule.get("dwell_s", 0):
        return False
    if kind == "checkin":
        return bool(event["zone"] == rule["zone"])
    if kind == "time_window":
        local = _local_time(event["start"], rule.get("tz", DEFAULT_TZ))
        start, end = time.fromisoformat(rule["start"]), time.fromisoformat(rule["end"])
        return event["zone"] == rule["zone"] and start <= local <= end
    # sequence: visit zones[0], zones[1], ... in order, the whole run within `within_s`
    zones, seq = rule["zones"], state["seq"].get(str(i), {"next": 0, "t0": None})
    restart = {"next": 1, "t0": event["start"]}
    if seq["next"] > 0 and event["zone"] == zones[seq["next"]] and event["start"] >= seq["t0"]:
        in_time = event["start"] - seq["t0"] <= rule.get("within_s", float("inf"))
        if in_time:
            seq = {"next": seq["next"] + 1, "t0": seq["t0"]}
        else:
            seq = restart if event["zone"] == zones[0] else {"next": 0, "t0": None}
    elif event["zone"] == zones[0]:
        seq = restart  # (re)start: a later visit to the first zone gets a fresh time budget
    state["seq"][str(i)] = seq
    return bool(seq["next"] == len(zones))


def step(quest: Quest, state: State, event: Event) -> tuple[State, list[Event]]:
    """Apply one event. Completed rules and quests stay completed."""
    if state["completed"]:
        return state, []
    new: State = {
        "done": list(state["done"]),
        "seq": {k: dict(v) for k, v in state["seq"].items()},
        "completed": False,
    }
    out: list[Event] = []
    for i, rule in enumerate(quest["rules"]):
        if not new["done"][i] and _rule_met(rule, i, new, event):
            new["done"][i] = True
            out.append({"type": "rule_done", "quest": quest["id"], "rule": i})
    if all(new["done"]):
        new["completed"] = True
        out.append(
            {"type": "quest_completed", "quest": quest["id"], "reward": quest.get("reward", {})}
        )
    return new, out


def run(quest: Quest, events: list[Event], state: State | None = None) -> tuple[State, list[Event]]:
    state = state or initial_state(quest)
    emitted: list[Event] = []
    for e in events:
        state, out = step(quest, state, e)
        emitted += out
    return state, emitted
