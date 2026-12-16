from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import h3
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import mapping
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from xplore.content import Content, load_content
from xplore.db import get_session, sessionmaker
from xplore.geo.zones import coverage
from xplore.ingest import BatchIn, DuplicateBatchOtherUser, ingest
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
from xplore.settings import settings
from xplore.users import (
    UserCreate,
    UserManager,
    UserRead,
    UserUpdate,
    auth_backend,
    current_user,
    fastapi_users,
    get_user_manager,
)


async def seed(session: AsyncSession, content: Content) -> None:
    """Upsert zones and quests from data/ so content stays version-controlled."""
    for slug, z in content.zones.items():
        values = {
            "slug": slug,
            "name": z.name,
            "osm_id": z.osm_id or "",
            "geometry_kind": content.zone_kinds[slug],
            "geom": from_shape(z.geom, 4326),
        }
        stmt = insert(Zone).values(values)
        await session.execute(stmt.on_conflict_do_update(index_elements=["slug"], set_=values))
    await session.execute(delete(Zone).where(Zone.slug.not_in(list(content.zones))))
    for slug, q in content.quests.items():
        qv: dict[str, Any] = {"slug": slug, "definition": q, "version": int(q.get("version", 1))}
        qstmt = insert(Quest).values(qv)
        await session.execute(qstmt.on_conflict_do_update(index_elements=["slug"], set_=qv))
    await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.content = load_content(settings().data_dir)
    async with sessionmaker()() as session:
        await seed(session, app.state.content)
    yield


app = FastAPI(title="Xplore API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings().cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"])
app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"]
)
app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"]
)


def content_of(request: Request) -> Content:
    c: Content = request.app.state.content
    return c


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/zones")
async def zones(content: Content = Depends(content_of)) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "attribution": "© OpenStreetMap contributors, ODbL",
        "features": [
            {
                "type": "Feature",
                "geometry": mapping(z.geom),
                "properties": {
                    "slug": s,
                    "name": z.name,
                    "osm_id": z.osm_id,
                    "geometry": content.zone_kinds[s],
                },
            }
            for s, z in content.zones.items()
        ],
    }


@app.get("/quests")
async def quests(content: Content = Depends(content_of)) -> list[dict[str, Any]]:
    return list(content.quests.values())


@app.post("/batches")
async def post_batch(
    batch: BatchIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    content: Content = Depends(content_of),
) -> dict[str, Any]:
    try:
        out = await ingest(session, user, batch, content)
    except DuplicateBatchOtherUser:
        raise HTTPException(409, "batch_id already used") from None
    out["new_cells"] = [h3.int_to_str(c) for c in out["new_cells"]]
    out["progress"] = await _progress(session, user, content)
    return out


async def _user_cells(session: AsyncSession, user: User) -> set[int]:
    return set(
        await session.scalars(select(ExploredCell.h3).where(ExploredCell.user_id == user.id))
    )


async def _progress(session: AsyncSession, user: User, content: Content) -> dict[str, Any]:
    cells = await _user_cells(session, user)
    visited = set(
        await session.scalars(
            select(Zone.slug)
            .join(Checkin, Checkin.zone_id == Zone.id)
            .where(Checkin.user_id == user.id)
        )
    )
    return {
        "cells": len(cells),
        "exploration_pct": 100 * len(cells & content.city_cells) / len(content.city_cells),
        "zones": [
            {"slug": s, "coverage": coverage(zc, cells), "checked_in": s in visited}
            for s, zc in content.zone_cells.items()
        ],
    }


@app.get("/me/progress")
async def me_progress(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    content: Content = Depends(content_of),
) -> dict[str, Any]:
    return await _progress(session, user, content)


@app.get("/me/cells")
async def me_cells(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> list[str]:
    return [h3.int_to_str(c) for c in await _user_cells(session, user)]


@app.get("/me/quests")
async def me_quests(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(Quest.slug, QuestProgress.state, QuestProgress.completed_at)
        .join(QuestProgress, QuestProgress.quest_id == Quest.id)
        .where(QuestProgress.user_id == user.id)
    )
    return [{"quest": s, "state": st, "completed_at": c} for s, st, c in rows]


@app.get("/me/badges")
async def me_badges(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    content: Content = Depends(content_of),
) -> list[dict[str, Any]]:
    """Badges from completed quests."""
    done = await session.execute(
        select(Quest.slug, QuestProgress.completed_at)
        .join(QuestProgress, QuestProgress.quest_id == Quest.id)
        .where(QuestProgress.user_id == user.id, QuestProgress.completed_at.is_not(None))
    )
    out = []
    for slug, at in done:
        q = content.quests.get(slug, {})
        reward = q.get("reward", {})
        out.append(
            {
                "badge": reward.get("badge"),
                "xp": reward.get("xp", 0),
                "quest": slug,
                "title": q.get("title"),
                "earned_at": at,
            }
        )
    return out


@app.get("/me/export")
async def me_export(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """Everything stored about the user (GDPR-style data export)."""
    cells = await session.execute(
        select(ExploredCell.h3, ExploredCell.first_seen_at).where(ExploredCell.user_id == user.id)
    )
    checkins = await session.execute(
        select(Zone.slug, Checkin.started_at, Checkin.dwell_s)
        .join(Zone, Zone.id == Checkin.zone_id)
        .where(Checkin.user_id == user.id)
    )
    batches = await session.execute(
        select(LocationBatch.batch_id, LocationBatch.received_at, LocationBatch.n_points).where(
            LocationBatch.user_id == user.id
        )
    )
    raw = await session.execute(
        select(RawPoint.ts, RawPoint.geom, RawPoint.accuracy_m)
        .where(RawPoint.user_id == user.id)
        .order_by(RawPoint.ts)
    )
    return {
        "user": {"id": str(user.id), "email": user.email, "created_at": user.created_at},
        "explored_cells": [{"h3": h3.int_to_str(c), "first_seen_at": t} for c, t in cells],
        "checkins": [{"zone": z, "started_at": s, "dwell_s": d} for z, s, d in checkins],
        "batches": [{"batch_id": str(b), "received_at": r, "n_points": n} for b, r, n in batches],
        "raw_points_last_7_days": [
            {"ts": ts, "lat": to_shape(g).y, "lon": to_shape(g).x, "accuracy_m": a}
            for ts, g, a in raw
        ],
        "quest_progress": await me_quests(user, session),
    }


@app.delete("/me", status_code=204)
async def delete_me(
    user: User = Depends(current_user), manager: UserManager = Depends(get_user_manager)
) -> Response:
    """Delete the account; cells, check-ins, batches, raw points and quests cascade."""
    await manager.delete(user)
    return Response(status_code=204)
