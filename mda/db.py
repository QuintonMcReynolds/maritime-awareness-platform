"""Database schema (SQLAlchemy Core) and engine factory.

PostgreSQL in every deployed environment; SQLite only for fast unit tests.
Schema changes ship as Alembic-style migrations in production; `create_all` is
used for tests and local bootstrap only.
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.engine import Engine

from mda.config import secret

metadata = MetaData()

vessels = Table(
    "vessels", metadata,
    Column("mmsi", String(9), primary_key=True),
    Column("name", String(64)),
    Column("ship_type", String(32)),
    Column("flag", String(2)),
    Column("first_seen", DateTime(timezone=True), nullable=False),
    Column("last_seen", DateTime(timezone=True), nullable=False),
)

positions = Table(
    "positions", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("mmsi", String(9), ForeignKey("vessels.mmsi"), nullable=False),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("sog", Float),           # speed over ground, knots
    Column("cog", Float),           # course over ground, degrees
    Column("batch_id", String(64), nullable=False),
    UniqueConstraint("mmsi", "ts", name="uq_positions_mmsi_ts"),   # makes reloads idempotent
)
Index("ix_positions_ts", positions.c.ts)

alerts = Table(
    "alerts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("mmsi", String(9), ForeignKey("vessels.mmsi"), nullable=False),
    Column("kind", String(32), nullable=False),      # AIS_GAP | POSITION_JUMP | ZONE_ENTRY
    Column("severity", String(8), nullable=False),   # low | medium | high
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("details", JSON, nullable=False),
    Column("batch_id", String(64), nullable=False),
    UniqueConstraint("mmsi", "kind", "ts", name="uq_alerts_mmsi_kind_ts"),
)
Index("ix_alerts_kind_ts", alerts.c.kind, alerts.c.ts)

quality_runs = Table(
    "quality_runs", metadata,
    Column("batch_id", String(64), primary_key=True),
    Column("source", String(512), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("rows_in", Integer, nullable=False),
    Column("rows_loaded", Integer, nullable=False),
    Column("rows_rejected", Integer, nullable=False),
    Column("reject_reasons", JSON, nullable=False),
    Column("alerts_raised", Integer, nullable=False),
)


def get_engine(url: str | None = None) -> Engine:
    url = url or secret("DATABASE_URL") or "sqlite+pysqlite:///./mda.db"
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("postgresql"):
        # API contract: every timestamp leaves the service in UTC, whatever the server's default zone
        kwargs["connect_args"] = {"options": "-c timezone=UTC"}
    return create_engine(url, **kwargs)
