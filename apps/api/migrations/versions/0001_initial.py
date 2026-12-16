"""Initial schema: users, zones, explored cells, batches, raw points, check-ins, quests.

Revision ID: 0001
"""

import fastapi_users_db_sqlalchemy
import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None

UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def user_fk(pk: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        "user_id",
        UUID,
        sa.ForeignKey("user.id", ondelete="CASCADE"),
        primary_key=pk,
        nullable=False,
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table(
        "user",
        sa.Column("id", fastapi_users_db_sqlalchemy.generics.GUID(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("hashed_password", sa.String(1024), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("is_superuser", sa.Boolean, nullable=False),
        sa.Column("is_verified", sa.Boolean, nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_email", "user", ["email"], unique=True)
    op.create_table(
        "zones",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.String, nullable=False, unique=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("osm_id", sa.String, nullable=False),
        sa.Column("geometry_kind", sa.String, nullable=False),
        sa.Column(
            "geom", geoalchemy2.Geometry("GEOMETRY", srid=4326, spatial_index=False), nullable=False
        ),
    )
    op.execute("CREATE INDEX ix_zones_geom ON zones USING gist (geom)")
    op.create_table(
        "explored_cells",
        user_fk(pk=True),
        sa.Column("h3", sa.BigInteger, primary_key=True),
        sa.Column("first_seen_at", TS, nullable=False),
    )
    op.create_table(
        "location_batches",
        sa.Column("batch_id", UUID, primary_key=True),
        user_fk(),
        sa.Column("received_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("n_points", sa.Integer, nullable=False),
    )
    op.create_index("ix_location_batches_user_id", "location_batches", ["user_id"])
    op.create_table(
        "raw_points",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        user_fk(),
        sa.Column("ts", TS, nullable=False),
        sa.Column(
            "geom", geoalchemy2.Geometry("POINT", srid=4326, spatial_index=False), nullable=False
        ),
        sa.Column("accuracy_m", sa.Float, nullable=True),
    )
    op.create_index("ix_raw_points_user_id", "raw_points", ["user_id"])
    op.create_index("ix_raw_points_ts", "raw_points", ["ts"])
    op.create_table(
        "checkins",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        user_fk(),
        sa.Column(
            "zone_id", sa.Integer, sa.ForeignKey("zones.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("dwell_s", sa.Float, nullable=False),
        sa.UniqueConstraint("user_id", "zone_id", "started_at"),
    )
    op.create_index("ix_checkins_user_id", "checkins", ["user_id"])
    op.create_table(
        "quests",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.String, nullable=False, unique=True),
        sa.Column("definition", postgresql.JSONB, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
    )
    op.create_table(
        "quest_progress",
        user_fk(pk=True),
        sa.Column(
            "quest_id", sa.Integer, sa.ForeignKey("quests.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("state", postgresql.JSONB, nullable=False),
        sa.Column("completed_at", TS, nullable=True),
    )


def downgrade() -> None:
    for t in (
        "quest_progress",
        "quests",
        "checkins",
        "raw_points",
        "location_batches",
        "explored_cells",
        "zones",
        "user",
    ):
        op.drop_table(t)
