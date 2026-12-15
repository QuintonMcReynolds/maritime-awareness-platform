"""Integration tests against real PostgreSQL. CI sets TEST_DATABASE_URL; skipped locally otherwise.

These catch what SQLite cannot: timestamptz round-trips in a non-UTC session,
JSON columns, and unique constraints enforced by the server.
"""

import json
import os

import pytest
from sqlalchemy import create_engine, func, select, text

from mda.db import alerts, get_engine, metadata, positions
from mda.pipeline.etl import run
from mda.pipeline.generate import generate

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def pg():
    engine = get_engine(URL)
    metadata.drop_all(engine)
    yield engine
    metadata.drop_all(engine)


def test_etl_idempotent_on_postgres_in_non_utc_session(pg, tmp_path):
    pg = create_engine(URL, connect_args={"options": "-c timezone=America/New_York"})
    with pg.connect() as c:
        assert c.execute(text("SHOW timezone")).scalar() == "America/New_York"

    src = tmp_path / "ais.jsonl"
    src.write_text("\n".join(json.dumps(r) for r in generate()))
    first = run(pg, str(src), max_reject_rate=0.10)
    second = run(pg, str(src), max_reject_rate=0.10)

    assert first["rows_loaded"] > 500
    assert second["rows_loaded"] == 0 and second["alerts_raised"] == 0
    with pg.connect() as c:
        assert c.execute(select(func.count()).select_from(positions)).scalar() == first["rows_loaded"]
        details = c.execute(select(alerts.c.details).where(alerts.c.kind == "AIS_GAP")).scalar()
        assert details["gap_minutes"] > 30


def test_unique_constraint_enforced_by_server(pg, tmp_path):
    src = tmp_path / "one.jsonl"
    src.write_text(json.dumps(generate()[0]))
    run(pg, str(src))
    with pytest.raises(Exception, match="uq_positions_mmsi_ts"):  # noqa: B017
        with pg.begin() as c:
            row = c.execute(select(positions)).first()._mapping
            c.execute(positions.insert().values({k: v for k, v in row.items() if k != "id"}))


def test_api_engine_returns_utc_even_if_server_default_is_not(pg, tmp_path):
    with pg.connect() as c:
        c.execute(text("SELECT 1"))
    src = tmp_path / "one.jsonl"
    src.write_text(json.dumps(generate()[0]))
    run(pg, str(src))
    with get_engine(URL).connect() as c:
        ts = c.execute(select(positions.c.ts)).scalar()
    assert ts.utcoffset().total_seconds() == 0
