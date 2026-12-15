"""Behavioral detections on validated tracks.

- AIS_GAP:       transponder silent longer than a threshold ("going dark")
- POSITION_JUMP: consecutive fixes imply an impossible speed (spoofing or bad GPS)
- ZONE_ENTRY:    a vessel enters a restricted polygon
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from mda.pipeline.quality import Report

EARTH_RADIUS_NM = 3440.065
GAP_THRESHOLD = timedelta(minutes=30)
IMPLIED_SPEED_LIMIT_KN = 60.0

# Example restricted area (synthetic): a box off the Virginia Capes, lon/lat ring
RESTRICTED_ZONES: dict[str, list[tuple[float, float]]] = {
    "CAPES-EXERCISE-AREA": [(-75.6, 36.7), (-75.2, 36.7), (-75.2, 37.0), (-75.6, 37.0)],
}


@dataclass(frozen=True)
class Alert:
    mmsi: str
    kind: str
    severity: str
    ts: datetime
    details: dict


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_NM * math.asin(math.sqrt(a))


def point_in_polygon(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def detect(reports: list[Report], zones: dict | None = None) -> list[Alert]:
    zones = RESTRICTED_ZONES if zones is None else zones
    tracks: dict[str, list[Report]] = defaultdict(list)
    for r in reports:
        tracks[r.mmsi].append(r)

    out: list[Alert] = []
    for mmsi, track in tracks.items():
        track.sort(key=lambda r: r.ts)
        prev = None
        prev_zones: set[str] = set()
        for cur in track:
            cur_zones = {z for z, ring in zones.items() if point_in_polygon(cur.lon, cur.lat, ring)}
            for z in cur_zones - prev_zones:
                out.append(Alert(mmsi, "ZONE_ENTRY", "high", cur.ts, {"zone": z, "lat": cur.lat, "lon": cur.lon}))
            if prev is not None:
                gap = cur.ts - prev.ts
                if gap > GAP_THRESHOLD:
                    out.append(Alert(mmsi, "AIS_GAP", "medium", cur.ts,
                                     {"gap_minutes": round(gap.total_seconds() / 60, 1),
                                      "last_seen": prev.ts.isoformat()}))
                hours = gap.total_seconds() / 3600
                if hours > 0:
                    dist = haversine_nm(prev.lat, prev.lon, cur.lat, cur.lon)
                    implied = dist / hours
                    if implied > IMPLIED_SPEED_LIMIT_KN:
                        out.append(Alert(mmsi, "POSITION_JUMP", "high", cur.ts,
                                         {"distance_nm": round(dist, 1), "implied_knots": round(implied, 1)}))
            prev, prev_zones = cur, cur_zones
    return out
