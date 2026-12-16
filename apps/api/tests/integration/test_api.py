"""API integration tests against a real PostGIS database.

Set XPLORE_TEST_DATABASE_URL (postgresql+asyncpg://...) to run; skipped otherwise.
The database is wiped and migrated by these tests: never point it at real data.
"""

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

URL = os.environ.get("XPLORE_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not URL, reason="XPLORE_TEST_DATABASE_URL not set"),
    pytest.mark.anyio,
]

if URL:
    os.environ["XPLORE_DATABASE_URL"] = URL
    os.environ.setdefault("XPLORE_JWT_SECRET", "test-secret-" + "x" * 40)

API = Path(__file__).resolve().parents[2]
CLOCK_TOWER = (30.3243, 78.0419)


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def migrated() -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    async def reset() -> None:
        engine = create_async_engine(URL or "")
        async with engine.begin() as conn:
            await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
            await conn.exec_driver_sql("CREATE SCHEMA public")
        await engine.dispose()

    asyncio.run(reset())
    subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=API,
        check=True,
        env={**os.environ, "XPLORE_DATABASE_URL": URL or ""},
    )


@pytest.fixture
async def client(migrated: None) -> AsyncIterator[Any]:
    import httpx

    from xplore.db import engine
    from xplore.main import app

    async with engine().begin() as conn:
        await conn.exec_driver_sql('TRUNCATE "user" CASCADE')
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    await engine().dispose()


async def signup(client: Any, email: str = "a@example.com") -> dict[str, str]:
    r = await client.post("/auth/register", json={"email": email, "password": "correct-horse-9"})
    assert r.status_code == 201, r.text
    r = await client.post(
        "/auth/jwt/login", data={"username": email, "password": "correct-horse-9"}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def walk(n: int, t0: float, step_deg: float = 0.00005, dt: float = 5.0) -> list[dict[str, Any]]:
    lat, lon = CLOCK_TOWER
    return [
        {"t": t0 + i * dt, "lat": lat, "lon": lon + i * step_deg, "accuracy_m": 6} for i in range(n)
    ]


def stay(n: int, t0: float, dt: float = 10.0) -> list[dict[str, Any]]:
    return [
        {"t": t0 + i * dt, "lat": CLOCK_TOWER[0], "lon": CLOCK_TOWER[1], "accuracy_m": 6}
        for i in range(n)
    ]


async def test_health_and_public_content(client: Any) -> None:
    assert (await client.get("/health")).json() == {"status": "ok"}
    zones = (await client.get("/zones")).json()
    assert len(zones["features"]) >= 15
    assert "OpenStreetMap" in zones["attribution"]
    assert isinstance((await client.get("/quests")).json(), list)


async def test_auth_required(client: Any) -> None:
    assert (await client.get("/me/progress")).status_code == 401
    assert (await client.post("/batches", json={})).status_code == 401


async def test_ingest_is_idempotent(client: Any) -> None:
    h = await signup(client)
    now = datetime.now(UTC).timestamp()
    body = {"batch_id": str(uuid.uuid4()), "mode": "walk", "points": walk(40, now - 300)}
    first = (await client.post("/batches", json=body, headers=h)).json()
    assert not first["duplicate"] and len(first["new_cells"]) > 0
    again = (await client.post("/batches", json=body, headers=h)).json()
    assert again["duplicate"] and again["new_cells"] == []
    assert again["progress"]["cells"] == first["progress"]["cells"]
    cells = (await client.get("/me/cells", headers=h)).json()
    assert len(cells) == first["progress"]["cells"]
    assert 0 < first["progress"]["exploration_pct"] < 1


async def test_batch_id_of_other_user_conflicts(client: Any) -> None:
    a, b = await signup(client, "a@example.com"), await signup(client, "b@example.com")
    body = {"batch_id": str(uuid.uuid4()), "points": walk(3, datetime.now(UTC).timestamp())}
    assert (await client.post("/batches", json=body, headers=a)).status_code == 200
    assert (await client.post("/batches", json=body, headers=b)).status_code == 409


async def test_checkin_spans_batches(client: Any) -> None:
    h = await signup(client)
    t0 = datetime.now(UTC).timestamp() - 600
    b1 = {"batch_id": str(uuid.uuid4()), "points": stay(5, t0)}  # 40 s: not enough alone
    r1 = (await client.post("/batches", json=b1, headers=h)).json()
    assert r1["checkins"] == []
    b2 = {"batch_id": str(uuid.uuid4()), "points": stay(5, t0 + 50)}  # visit now spans 90 s
    r2 = (await client.post("/batches", json=b2, headers=h)).json()
    # Paltan Bazaar and Rajpur Road both start at the Clock Tower, so standing there counts
    # as a visit to all three
    assert {c["zone"] for c in r2["checkins"]} == {"clock-tower", "paltan-bazaar", "rajpur-road"}
    progress = (await client.get("/me/progress", headers=h)).json()
    clock = next(z for z in progress["zones"] if z["slug"] == "clock-tower")
    assert clock["checked_in"] and clock["coverage"] == 1.0


async def test_drive_by_is_not_a_checkin(client: Any) -> None:
    h = await signup(client)
    lat, lon = CLOCK_TOWER
    t0 = datetime.now(UTC).timestamp() - 300
    pts = [
        {"t": t0 + i, "lat": lat, "lon": lon - 0.002 + i * 0.00015, "accuracy_m": 6}
        for i in range(30)
    ]  # ~15 m/s straight past the tower
    r = (
        await client.post(
            "/batches",
            json={"batch_id": str(uuid.uuid4()), "mode": "ride", "points": pts},
            headers=h,
        )
    ).json()
    assert r["checkins"] == []


async def test_raw_points_expire_after_7_days(client: Any) -> None:
    from sqlalchemy import func, select

    from xplore.db import sessionmaker
    from xplore.models import RawPoint, User

    h = await signup(client)
    old = datetime.now(UTC) - timedelta(days=8)
    async with sessionmaker()() as s:
        uid = await s.scalar(select(User.id))
        s.add(RawPoint(user_id=uid, ts=old, geom="SRID=4326;POINT(78.04 30.32)", accuracy_m=5))
        await s.commit()
    body = {"batch_id": str(uuid.uuid4()), "points": walk(3, datetime.now(UTC).timestamp())}
    await client.post("/batches", json=body, headers=h)
    async with sessionmaker()() as s:
        oldest = await s.scalar(select(func.min(RawPoint.ts)))
    assert oldest is not None and oldest > old


async def test_rejects_oversized_batch(client: Any) -> None:
    h = await signup(client)
    body = {"batch_id": str(uuid.uuid4()), "points": walk(5001, 0)}
    assert (await client.post("/batches", json=body, headers=h)).status_code == 422


async def test_export_then_delete_account(client: Any) -> None:
    from sqlalchemy import func, select

    from xplore.db import sessionmaker
    from xplore.models import ExploredCell, RawPoint

    h = await signup(client)
    t0 = datetime.now(UTC).timestamp() - 600
    await client.post(
        "/batches", json={"batch_id": str(uuid.uuid4()), "points": stay(10, t0)}, headers=h
    )
    export = (await client.get("/me/export", headers=h)).json()
    assert export["user"]["email"] == "a@example.com"
    assert export["explored_cells"] and export["checkins"] and export["raw_points_last_7_days"]
    assert len(export["batches"]) == 1

    assert (await client.delete("/me", headers=h)).status_code == 204
    async with sessionmaker()() as s:
        assert await s.scalar(select(func.count()).select_from(ExploredCell)) == 0
        assert await s.scalar(select(func.count()).select_from(RawPoint)) == 0
    r = await client.post(
        "/auth/jwt/login", data={"username": "a@example.com", "password": "correct-horse-9"}
    )
    assert r.status_code == 400


async def test_quest_completes_and_awards_badge(client: Any) -> None:
    h = await signup(client)
    t0 = datetime.now(UTC).timestamp() - 900
    r = (
        await client.post(
            "/batches", json={"batch_id": str(uuid.uuid4()), "points": stay(15, t0)}, headers=h
        )
    ).json()
    done = [e["quest"] for e in r["quest_events"] if e["type"] == "quest_completed"]
    assert "clock-tower" in done and "paltan-deep-dive" not in done  # 140 s stay, no coverage
    mine = {q["quest"]: q for q in (await client.get("/me/quests", headers=h)).json()}
    assert mine["clock-tower"]["completed_at"] is not None
    assert mine["paltan-deep-dive"]["state"]["done"] == [False, True]  # the 120 s stop counted
    badges = (await client.get("/me/badges", headers=h)).json()
    assert "town-centre" in {b["badge"] for b in badges}
    # the same batch again changes nothing and emits nothing
    again = {"batch_id": str(uuid.uuid4()), "points": stay(15, t0)}
    r2 = (await client.post("/batches", json=again, headers=h)).json()
    assert not [e for e in r2["quest_events"] if e["quest"] == "clock-tower"]
