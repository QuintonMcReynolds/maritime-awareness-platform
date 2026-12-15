"""Data quality rules for raw AIS position reports.

Every rule has a stable name. A record that fails any rule is rejected with
that name, so rejects can be counted, trended in Splunk, and gated in Airflow.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

MAX_SOG_KNOTS = 102.2          # AIS "not available" is 102.3; anything above is invalid
FUTURE_TOLERANCE = timedelta(minutes=5)


@dataclass
class Report:
    mmsi: str
    ts: datetime
    lat: float
    lon: float
    sog: float | None
    cog: float | None
    name: str | None = None
    ship_type: str | None = None
    flag: str | None = None


@dataclass
class QualityResult:
    valid: list[Report] = field(default_factory=list)
    rejects: list[dict] = field(default_factory=list)

    @property
    def reasons(self) -> dict[str, int]:
        return dict(Counter(r["rule"] for r in self.rejects))

    @property
    def reject_rate(self) -> float:
        total = len(self.valid) + len(self.rejects)
        return len(self.rejects) / total if total else 0.0


def _parse_ts(value) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _float_or_none(v):
    return None if v in (None, "") else float(v)


def check(raw: dict, now: datetime | None = None) -> tuple[Report | None, str | None]:
    """Return (report, None) if valid, else (None, rule_name)."""
    now = now or datetime.now(UTC)
    mmsi = str(raw.get("mmsi", "")).strip()
    if not (mmsi.isdigit() and len(mmsi) == 9):
        return None, "mmsi_format"
    if not 201 <= int(mmsi[:3]) <= 775:            # Maritime Identification Digits of ship stations
        return None, "mmsi_mid_range"
    try:
        ts = _parse_ts(raw["ts"])
    except (KeyError, ValueError, TypeError):
        return None, "timestamp_unparseable"
    if ts > now + FUTURE_TOLERANCE:
        return None, "timestamp_future"
    try:
        lat, lon = float(raw["lat"]), float(raw["lon"])
        sog, cog = _float_or_none(raw.get("sog")), _float_or_none(raw.get("cog"))
    except (KeyError, ValueError, TypeError):
        return None, "numeric_unparseable"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, "position_out_of_range"
    if lat == 0 and lon == 0:
        return None, "position_null_island"        # common GPS-not-fixed default
    if sog is not None and not 0 <= sog <= MAX_SOG_KNOTS:
        return None, "sog_out_of_range"
    if cog is not None and not 0 <= cog < 360:
        return None, "cog_out_of_range"
    return Report(mmsi, ts, lat, lon, sog, cog, raw.get("name"), raw.get("ship_type"), raw.get("flag")), None


def validate(records: list[dict], now: datetime | None = None) -> QualityResult:
    result = QualityResult()
    seen: set[tuple[str, datetime]] = set()
    for i, raw in enumerate(records):
        report, rule = check(raw, now)
        if report and (report.mmsi, report.ts) in seen:
            report, rule = None, "duplicate"
        if report:
            seen.add((report.mmsi, report.ts))
            result.valid.append(report)
        else:
            result.rejects.append({"line": i + 1, "rule": rule, "mmsi": str(raw.get("mmsi", ""))[:16]})
    return result
