import pytest
from fastapi.testclient import TestClient

from mda.api.main import create_app
from mda.db import get_engine
from mda.pipeline.generate import generate

TOKEN = "test-token-not-a-secret"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MDA_INGEST_TOKEN", TOKEN)
    app = create_app(get_engine(f"sqlite+pysqlite:///{tmp_path}/api.db"))
    return TestClient(app)


def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


def clean_records():
    seen, out = set(), []
    for r in _filtered():
        if (r["mmsi"], r["ts"]) not in seen:
            seen.add((r["mmsi"], r["ts"]))
            out.append(r)
    return out


def _filtered():
    return [r for r in generate() if str(r.get("mmsi", "")).startswith(("338", "366", "636", "538", "355"))
            and r.get("ts") != "not-a-date" and r.get("lat") not in (95.0, 0) and r.get("sog") != 140]


def test_health_and_security_headers(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff" and "x-request-id" in r.headers
    assert client.get("/readyz").json() == {"status": "ready"}


def test_ingest_requires_token(client):
    body = {"records": clean_records()[:5]}
    assert client.post("/v1/ingest", json=body).status_code == 401
    assert client.post("/v1/ingest", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_ingest_disabled_without_configured_token(tmp_path, monkeypatch):
    monkeypatch.delenv("MDA_INGEST_TOKEN", raising=False)
    c = TestClient(create_app(get_engine(f"sqlite+pysqlite:///{tmp_path}/x.db")))
    assert c.post("/v1/ingest", json={"records": [{}]}, headers=auth()).status_code == 503


def test_ingest_then_query(client):
    r = client.post("/v1/ingest", json={"source": "unit", "records": clean_records()}, headers=auth())
    assert r.status_code == 202, r.text
    assert r.json()["rows_loaded"] > 500

    vessels = client.get("/v1/vessels").json()
    assert len(vessels) == 12
    mmsi = vessels[0]["mmsi"]
    assert client.get(f"/v1/vessels/{mmsi}").json()["mmsi"] == mmsi
    track = client.get(f"/v1/vessels/{mmsi}/track").json()
    assert track == sorted(track, key=lambda p: p["ts"])

    assert set(client.get("/v1/alerts/summary").json()) == {"AIS_GAP", "POSITION_JUMP", "ZONE_ENTRY"}
    gaps = client.get("/v1/alerts", params={"kind": "AIS_GAP"}).json()
    assert gaps and all(a["kind"] == "AIS_GAP" for a in gaps)
    assert client.get("/v1/quality/latest").json()["rows_rejected"] == 0


def test_ingest_rejects_dirty_batch_with_422(client):
    bad = [{"mmsi": "1", "ts": "2026-12-01T00:00:00Z", "lat": 1, "lon": 1}] * 20
    assert client.post("/v1/ingest", json={"records": bad}, headers=auth()).status_code == 422


def test_input_validation(client):
    assert client.get("/v1/alerts", params={"kind": "DROP TABLE"}).status_code == 422
    assert client.get("/v1/vessels", params={"limit": 100000}).status_code == 422
    assert client.get("/v1/vessels/000000000").status_code == 404


def test_token_read_from_file(tmp_path, monkeypatch):
    f = tmp_path / "token"
    f.write_text("file-token\n")
    monkeypatch.delenv("MDA_INGEST_TOKEN", raising=False)
    monkeypatch.setenv("MDA_INGEST_TOKEN_FILE", str(f))
    c = TestClient(create_app(get_engine(f"sqlite+pysqlite:///{tmp_path}/f.db")))
    ok = c.post("/v1/ingest", json={"records": clean_records()[:3]}, headers={"Authorization": "Bearer file-token"})
    assert ok.status_code == 202
