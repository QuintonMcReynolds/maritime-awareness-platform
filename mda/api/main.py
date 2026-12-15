"""Maritime Domain Awareness REST API.

Read endpoints serve analysts and downstream systems; POST /v1/ingest lets a
trusted producer push a batch. Writes require a bearer token (in production,
injected from AWS Secrets Manager via the CSI driver; never baked into images).

Run with:  uvicorn mda.api.main:create_app --factory
"""

from __future__ import annotations

import hmac
import logging
import os
import time
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, text
from sqlalchemy.engine import Engine

from mda import log as mdalog
from mda.config import secret
from mda.db import alerts, get_engine, metadata, positions, quality_runs, vessels
from mda.pipeline.etl import DataQualityGateError, batch_id_for, load

log = logging.getLogger("mda.api")
AlertKind = Literal["AIS_GAP", "POSITION_JUMP", "ZONE_ENTRY"]


# --- models -------------------------------------------------------------------------
class Vessel(BaseModel):
    mmsi: str
    name: str | None
    ship_type: str | None
    flag: str | None
    first_seen: datetime
    last_seen: datetime


class Position(BaseModel):
    ts: datetime
    lat: float
    lon: float
    sog: float | None
    cog: float | None


class AlertOut(BaseModel):
    id: int
    mmsi: str
    kind: str
    severity: str
    ts: datetime
    details: dict


class IngestRequest(BaseModel):
    source: str = Field(default="api", max_length=128)
    records: list[dict] = Field(min_length=1, max_length=10_000)


class Quality(BaseModel):
    batch_id: str
    source: str
    finished_at: datetime
    rows_in: int
    rows_loaded: int
    rows_rejected: int
    reject_reasons: dict
    alerts_raised: int


# --- app ----------------------------------------------------------------------------
def create_app(engine: Engine | None = None) -> FastAPI:
    mdalog.configure(os.environ.get("LOG_LEVEL", "INFO"))
    app = FastAPI(title="Maritime Domain Awareness API", version="1.0.0")
    app.state.engine = engine or get_engine()
    metadata.create_all(app.state.engine)

    def db() -> Engine:
        return app.state.engine

    def require_token(authorization: Annotated[str | None, Header()] = None) -> str:
        expected = secret("MDA_INGEST_TOKEN")
        if not expected:
            raise HTTPException(503, "ingest disabled: no token configured")
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), expected.encode()):
            raise HTTPException(401, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})
        return "ingest-client"

    @app.middleware("http")
    async def audit_and_headers(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        start = time.perf_counter()
        response = await call_next(request)
        response.headers.update({
            "x-request-id": rid,
            "x-content-type-options": "nosniff",
            "x-frame-options": "DENY",
            "cache-control": "no-store",
            "strict-transport-security": "max-age=31536000; includeSubDomains",
        })
        log.info("request", extra={"event": "http_request", "request_id": rid, "method": request.method,
                                   "path": request.url.path, "status": response.status_code,
                                   "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                                   "client": request.client.host if request.client else None})
        return response

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    def readyz(engine: Engine = Depends(db)):
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - readiness must never raise
            log.warning("readiness failed", extra={"event": "readyz_failed", "error": str(exc)[:200]})
            raise HTTPException(503, "database unavailable") from None
        return {"status": "ready"}

    @app.get("/v1/vessels", response_model=list[Vessel])
    def list_vessels(engine: Engine = Depends(db), limit: int = Query(100, ge=1, le=1000),
                     offset: int = Query(0, ge=0)):
        q = select(vessels).order_by(desc(vessels.c.last_seen)).limit(limit).offset(offset)
        with engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q)]

    @app.get("/v1/vessels/{mmsi}", response_model=Vessel)
    def get_vessel(mmsi: str, engine: Engine = Depends(db)):
        with engine.connect() as c:
            row = c.execute(select(vessels).where(vessels.c.mmsi == mmsi)).first()
        if not row:
            raise HTTPException(404, "vessel not found")
        return dict(row._mapping)

    @app.get("/v1/vessels/{mmsi}/track", response_model=list[Position])
    def track(mmsi: str, engine: Engine = Depends(db), since: datetime | None = None,
              limit: int = Query(1000, ge=1, le=10_000)):
        q = select(positions.c.ts, positions.c.lat, positions.c.lon, positions.c.sog, positions.c.cog) \
            .where(positions.c.mmsi == mmsi)
        if since:
            q = q.where(positions.c.ts >= since)
        with engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q.order_by(positions.c.ts).limit(limit))]

    @app.get("/v1/alerts", response_model=list[AlertOut])
    def list_alerts(engine: Engine = Depends(db), kind: AlertKind | None = None,
                    severity: Literal["low", "medium", "high"] | None = None,
                    limit: int = Query(100, ge=1, le=1000)):
        q = select(alerts).order_by(desc(alerts.c.ts)).limit(limit)
        if kind:
            q = q.where(alerts.c.kind == kind)
        if severity:
            q = q.where(alerts.c.severity == severity)
        with engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q)]

    @app.get("/v1/alerts/summary")
    def alert_summary(engine: Engine = Depends(db)):
        q = select(alerts.c.kind, func.count()).group_by(alerts.c.kind)
        with engine.connect() as c:
            return {k: n for k, n in c.execute(q)}

    @app.get("/v1/quality/latest", response_model=Quality)
    def latest_quality(engine: Engine = Depends(db)):
        with engine.connect() as c:
            row = c.execute(select(quality_runs).order_by(desc(quality_runs.c.finished_at)).limit(1)).first()
        if not row:
            raise HTTPException(404, "no batches loaded yet")
        return dict(row._mapping)

    @app.post("/v1/ingest", status_code=202)
    def ingest(body: IngestRequest, engine: Engine = Depends(db), client: str = Depends(require_token)):
        source = f"api:{client}:{body.source}"
        try:
            summary = load(engine, batch_id_for(source, body.records), source, body.records)
        except DataQualityGateError as exc:
            raise HTTPException(422, str(exc)) from None
        return {k: v for k, v in summary.items() if k != "finished_at"}

    return app

