import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from mda.db import alerts, get_engine, positions, quality_runs, vessels
from mda.pipeline.detect import Alert, detect, haversine_nm, point_in_polygon
from mda.pipeline.etl import DataQualityGateError, extract, run
from mda.pipeline.generate import generate
from mda.pipeline.quality import Report, check, validate

T0 = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def rec(**kw):
    base = {"mmsi": "338123456", "ts": T0.isoformat(), "lat": 36.9, "lon": -75.9, "sog": 10, "cog": 90}
    return {**base, **kw}


# --- quality rules ------------------------------------------------------------------
@pytest.mark.parametrize("bad, rule", [
    ({"mmsi": "12345"}, "mmsi_format"),
    ({"mmsi": "999123456"}, "mmsi_mid_range"),
    ({"ts": "yesterday"}, "timestamp_unparseable"),
    ({"ts": (datetime.now(UTC) + timedelta(days=1)).isoformat()}, "timestamp_future"),
    ({"lat": "north"}, "numeric_unparseable"),
    ({"lat": 91}, "position_out_of_range"),
    ({"lat": 0, "lon": 0}, "position_null_island"),
    ({"sog": 140}, "sog_out_of_range"),
    ({"cog": 360}, "cog_out_of_range"),
])
def test_each_rule_rejects(bad, rule):
    report, got = check(rec(**bad))
    assert report is None and got == rule


def test_valid_record_passes_and_naive_ts_is_utc():
    report, rule = check(rec(ts="2026-12-01T06:00:00"))
    assert rule is None and report.ts.tzinfo is not None


def test_duplicates_rejected():
    qr = validate([rec(), rec()])
    assert len(qr.valid) == 1 and qr.reasons == {"duplicate": 1}


# --- detections ---------------------------------------------------------------------
def r(minutes, lat=36.9, lon=-75.9, mmsi="338123456"):
    return Report(mmsi, T0 + timedelta(minutes=minutes), lat, lon, 10, 90)


def test_haversine_one_degree_latitude_is_60nm():
    assert haversine_nm(0, 0, 1, 0) == pytest.approx(60.0, rel=0.01)


def test_point_in_polygon():
    ring = [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert point_in_polygon(0.5, 0.5, ring) and not point_in_polygon(1.5, 0.5, ring)


def test_gap_detected_only_over_threshold():
    kinds = [a.kind for a in detect([r(0), r(29), r(90)], zones={})]
    assert kinds == ["AIS_GAP"]


def test_position_jump():
    found = detect([r(0), r(6, lat=40.0)], zones={})
    assert [a.kind for a in found] == ["POSITION_JUMP"] and found[0].details["implied_knots"] > 1000


def test_zone_entry_fires_once_per_entry():
    zone = {"Z": [(-76, 36), (-75, 36), (-75, 37), (-76, 37)]}
    found = detect([r(0, lat=35.5), r(6, lat=36.5), r(12, lat=36.6), r(18, lat=35.5), r(24, lat=36.5)], zones=zone)
    assert [a.kind for a in found if a.kind == "ZONE_ENTRY"] == ["ZONE_ENTRY", "ZONE_ENTRY"]
    assert all(isinstance(a, Alert) for a in found)


# --- end to end ETL -----------------------------------------------------------------
@pytest.fixture
def sample(tmp_path):
    p = tmp_path / "ais.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in generate()) + "\nnot json at all\n")
    return str(p)


@pytest.fixture
def engine(tmp_path):
    return get_engine(f"sqlite+pysqlite:///{tmp_path}/t.db")


def test_extract_keeps_malformed_lines_as_rejects(sample):
    rows = extract(sample)
    assert any("_malformed" in x for x in rows)


def test_etl_end_to_end_and_idempotent(engine, sample):
    first = run(engine, sample, max_reject_rate=0.10)
    assert first["rows_rejected"] == 8                 # 7 injected defects + 1 malformed line
    assert first["rows_loaded"] > 500
    kinds = {k for (k,) in engine.connect().execute(select(alerts.c.kind).distinct())}
    assert kinds == {"AIS_GAP", "POSITION_JUMP", "ZONE_ENTRY"}

    second = run(engine, sample, max_reject_rate=0.10)
    assert second["rows_loaded"] == 0 and second["alerts_raised"] == 0
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(positions)).scalar() == first["rows_loaded"]
        assert c.execute(select(func.count()).select_from(vessels)).scalar() == 12
        assert c.execute(select(func.count()).select_from(quality_runs)).scalar() == 1


def test_quality_gate_blocks_bad_batch(engine, tmp_path):
    p = tmp_path / "bad.jsonl"
    p.write_text("\n".join(json.dumps(rec(mmsi="1")) for _ in range(10)) + "\n" + json.dumps(rec()))
    with pytest.raises(DataQualityGateError):
        run(engine, str(p))
