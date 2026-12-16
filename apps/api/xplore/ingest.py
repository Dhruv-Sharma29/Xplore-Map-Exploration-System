"""Batch ingest: raw fixes in, explored cells and check-ins out. Idempotent on batch_id."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from geoalchemy2.shape import to_shape
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from xplore.content import RES, Content
from xplore.geo.cells import explore_cells
from xplore.geo.checkins import detect_checkins
from xplore.geo.fix import Fix
from xplore.geo.pipeline import accepted_fixes
from xplore.geo.zones import coverage
from xplore.models import (
    Checkin,
    ExploredCell,
    LocationBatch,
    Quest,
    QuestProgress,
    RawPoint,
    User,
    Zone,
)
from xplore.quests import initial_state, run

RAW_TTL = timedelta(days=7)
CONTEXT = timedelta(minutes=30)  # earlier fixes re-read so filters and dwell span batches
MAX_POINTS = 5000


class PointIn(BaseModel):
    t: float = Field(description="Unix seconds")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)


class BatchIn(BaseModel):
    batch_id: uuid.UUID
    mode: Literal["walk", "ride"] = "walk"
    points: list[PointIn] = Field(max_length=MAX_POINTS)


class DuplicateBatchOtherUser(Exception):
    pass


def _ts(t: float) -> datetime:
    return datetime.fromtimestamp(t, UTC)


async def ingest(
    session: AsyncSession, user: User, batch: BatchIn, content: Content
) -> dict[str, Any]:
    now = datetime.now(UTC)
    uid = user.id
    claimed = await session.scalar(
        insert(LocationBatch)
        .values(batch_id=batch.batch_id, user_id=user.id, n_points=len(batch.points))
        .on_conflict_do_nothing()
        .returning(LocationBatch.batch_id)
    )
    if claimed is None:
        owner = await session.scalar(
            select(LocationBatch.user_id).where(LocationBatch.batch_id == batch.batch_id)
        )
        # nothing was written (the insert did nothing), so no rollback: keeps `user` loaded
        if owner != uid:
            raise DuplicateBatchOtherUser
        return {"duplicate": True, "new_cells": [], "checkins": [], "quest_events": []}

    # 7-day TTL on raw points. ponytail: purged on every ingest; move to a cron if ingest gets hot.
    await session.execute(delete(RawPoint).where(RawPoint.ts < now - RAW_TTL))

    pts = [p for p in batch.points if p.t <= now.timestamp() + 300]
    new = [Fix(p.t, p.lat, p.lon, p.accuracy_m) for p in pts]
    if not new:
        await session.commit()
        return {"duplicate": False, "new_cells": [], "checkins": [], "quest_events": []}
    start = _ts(min(f.t for f in new))
    rows = await session.execute(
        select(RawPoint.ts, RawPoint.geom, RawPoint.accuracy_m).where(
            RawPoint.user_id == user.id, RawPoint.ts >= start - CONTEXT
        )
    )
    context = []
    for ts, geom, acc in rows:
        p = to_shape(geom)
        context.append(Fix(ts.timestamp(), p.y, p.x, acc))
    session.add_all(
        RawPoint(
            user_id=user.id,
            ts=_ts(f.t),
            geom=f"SRID=4326;POINT({f.lon} {f.lat})",
            accuracy_m=f.accuracy_m,
        )
        for f in new
    )

    by_t = {f.t: f for f in context + new}
    ok = accepted_fixes(sorted(by_t.values(), key=lambda f: f.t), batch.mode)

    new_cells: list[int] = []
    cells = explore_cells(ok, RES)
    if cells:
        res = await session.scalars(
            insert(ExploredCell)
            .values([{"user_id": user.id, "h3": c, "first_seen_at": now} for c in cells])
            .on_conflict_do_nothing()
            .returning(ExploredCell.h3)
        )
        new_cells = list(res)

    checkins = []
    if ok:
        lats, lons = [f.lat for f in ok], [f.lon for f in ok]
        m = 0.0005  # ~50 m, covers the check-in margin
        envelope = func.ST_MakeEnvelope(
            min(lons) - m, min(lats) - m, max(lons) + m, max(lats) + m, 4326
        )
        near = await session.execute(
            select(Zone.id, Zone.slug).where(func.ST_Intersects(Zone.geom, envelope))
        )
        for zone_id, slug in near:
            for c in detect_checkins(ok, content.checkin_areas[slug]):
                stmt = insert(Checkin).values(
                    user_id=user.id, zone_id=zone_id, started_at=_ts(c.start), dwell_s=c.dwell_s
                )
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["user_id", "zone_id", "started_at"],
                        set_={"dwell_s": func.greatest(Checkin.dwell_s, stmt.excluded.dwell_s)},
                    )
                )
                checkins.append({"zone": slug, "started_at": c.start, "dwell_s": c.dwell_s})

    quest_events = await _advance_quests(session, uid, checkins, bool(new_cells), content)
    await session.commit()
    return {
        "duplicate": False,
        "new_cells": new_cells,
        "checkins": checkins,
        "quest_events": quest_events,
    }


async def _advance_quests(
    session: AsyncSession,
    uid: uuid.UUID,
    checkins: list[dict[str, Any]],
    cells_changed: bool,
    content: Content,
) -> list[dict[str, Any]]:
    """Feed this batch's check-ins (and new coverage) through the pure quest engine."""
    events: list[dict[str, Any]] = [
        {"type": "checkin", "zone": c["zone"], "start": c["started_at"], "dwell_s": c["dwell_s"]}
        for c in sorted(checkins, key=lambda c: c["started_at"])
    ]
    if cells_changed:
        q = select(ExploredCell.h3).where(ExploredCell.user_id == uid)
        cells = set(await session.scalars(q))
        events.append(
            {
                "type": "coverage",
                "zones": {s: coverage(zc, cells) for s, zc in content.zone_cells.items()},
            }
        )
    if not events:
        return []
    ids = dict((await session.execute(select(Quest.slug, Quest.id))).tuples().all())
    rows = await session.execute(select(QuestProgress).where(QuestProgress.user_id == uid))
    progress = {p.quest_id: p for p in rows.scalars()}
    emitted: list[dict[str, Any]] = []
    for slug, quest in content.quests.items():
        row = progress.get(ids[slug])
        state, out = run(quest, events, row.state if row else initial_state(quest))
        if not out:
            continue
        emitted += out
        done_at = datetime.now(UTC) if state["completed"] else None
        stmt = insert(QuestProgress).values(
            user_id=uid, quest_id=ids[slug], state=state, completed_at=done_at
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_id", "quest_id"],
                set_={"state": state, "completed_at": done_at},
            )
        )
    return emitted
