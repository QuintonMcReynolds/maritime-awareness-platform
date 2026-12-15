"""Extract -> validate -> detect -> load, as one idempotent batch.

Source can be a local JSON Lines file or an s3:// URI (boto3, optional extra).
Re-running the same batch loads nothing new: positions and alerts have natural
unique keys and inserts skip existing rows. Every run writes a quality record.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine

from mda.db import alerts, metadata, positions, quality_runs, vessels
from mda.pipeline.detect import detect
from mda.pipeline.quality import validate

log = logging.getLogger("mda.etl")


class DataQualityGateError(RuntimeError):
    """Raised when a batch's reject rate exceeds the allowed threshold."""


def extract(source: str) -> list[dict]:
    if source.startswith("s3://"):
        import boto3  # optional dependency: pip install .[aws]

        bucket, _, key = source[5:].partition("/")
        body = boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read().decode()
    else:
        with open(source, encoding="utf-8") as fh:
            body = fh.read()
    records = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            records.append({"_malformed": line[:80]})
    return records


def batch_id_for(source: str, records: list[dict]) -> str:
    h = hashlib.sha256(source.encode())
    for r in records:
        h.update(json.dumps(r, sort_keys=True).encode())
    return h.hexdigest()[:16]


def _existing(conn, table, cols, items) -> set[tuple]:
    """Keys already stored, limited to this batch's vessels and time window (index-friendly)."""
    if not items:
        return set()
    mmsis = sorted({i.mmsi for i in items})
    lo, hi = min(i.ts for i in items), max(i.ts for i in items)
    q = (select(*[table.c[c] for c in cols])
         .where(table.c.mmsi.in_(mmsis))
         .where(table.c.ts.between(lo, hi)))
    return {tuple(_norm(v) for v in r) for r in conn.execute(q).all()}


def _norm(v):
    if isinstance(v, datetime):
        return (v.astimezone(UTC) if v.tzinfo else v.replace(tzinfo=UTC)).isoformat()
    return v


def load(engine: Engine, batch_id: str, source: str, records: list[dict], max_reject_rate: float = 0.05) -> dict:
    metadata.create_all(engine)
    qr = validate(records)
    found = detect(qr.valid)

    with engine.begin() as conn:
        # vessels: insert new, extend last_seen on existing
        by_mmsi: dict[str, dict] = {}
        for r in qr.valid:
            v = by_mmsi.setdefault(r.mmsi, {"mmsi": r.mmsi, "name": r.name, "ship_type": r.ship_type,
                                           "flag": r.flag, "first_seen": r.ts, "last_seen": r.ts})
            v["first_seen"], v["last_seen"] = min(v["first_seen"], r.ts), max(v["last_seen"], r.ts)
        known = {row.mmsi: row for row in conn.execute(select(vessels)).all()}
        for mmsi, v in by_mmsi.items():
            if mmsi in known:
                last = known[mmsi].last_seen
                last = last if last.tzinfo else last.replace(tzinfo=UTC)
                if v["last_seen"] > last:
                    conn.execute(vessels.update().where(vessels.c.mmsi == mmsi).values(last_seen=v["last_seen"]))
            else:
                conn.execute(insert(vessels), [v])

        have_pos = _existing(conn, positions, ["mmsi", "ts"], qr.valid)
        new_pos = [{"mmsi": r.mmsi, "ts": r.ts, "lat": r.lat, "lon": r.lon, "sog": r.sog, "cog": r.cog,
                    "batch_id": batch_id}
                   for r in qr.valid if (r.mmsi, _norm(r.ts)) not in have_pos]
        if new_pos:
            conn.execute(insert(positions), new_pos)

        have_alert = _existing(conn, alerts, ["mmsi", "kind", "ts"], found)
        new_alerts = [{"mmsi": a.mmsi, "kind": a.kind, "severity": a.severity, "ts": a.ts,
                       "details": a.details, "batch_id": batch_id}
                      for a in found if (a.mmsi, a.kind, _norm(a.ts)) not in have_alert]
        if new_alerts:
            conn.execute(insert(alerts), new_alerts)

        summary = {"batch_id": batch_id, "source": source, "finished_at": datetime.now(UTC),
                   "rows_in": len(records), "rows_loaded": len(new_pos), "rows_rejected": len(qr.rejects),
                   "reject_reasons": qr.reasons, "alerts_raised": len(new_alerts)}
        conn.execute(quality_runs.delete().where(quality_runs.c.batch_id == batch_id))
        conn.execute(insert(quality_runs), [summary])

    for a in new_alerts:
        log.info("detection", extra={"event": "detection", "batch_id": batch_id, "mmsi": a["mmsi"],
                                     "kind": a["kind"], "severity": a["severity"], "alert_ts": a["ts"].isoformat(),
                                     **{f"detail_{k}": v for k, v in a["details"].items()}})
    log.info("batch loaded", extra={"event": "etl_batch", **{k: v for k, v in summary.items() if k != "finished_at"},
                                    "reject_rate": round(qr.reject_rate, 4)})
    if qr.reject_rate > max_reject_rate:
        log.error("data quality gate failed", extra={"event": "dq_gate_failed", "batch_id": batch_id,
                                                     "reject_rate": round(qr.reject_rate, 4)})
        raise DataQualityGateError(f"reject rate {qr.reject_rate:.1%} > {max_reject_rate:.0%} for batch {batch_id}")
    return summary


def run(engine: Engine, source: str, max_reject_rate: float = 0.05) -> dict:
    records = extract(source)
    return load(engine, batch_id_for(source, records), source, records, max_reject_rate)


if __name__ == "__main__":  # pragma: no cover
    import argparse

    from mda import log as mdalog
    from mda.db import get_engine

    mdalog.configure()
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--max-reject-rate", type=float, default=0.05)
    a = ap.parse_args()
    print(json.dumps(run(get_engine(), a.source, a.max_reject_rate), default=str, indent=2))
