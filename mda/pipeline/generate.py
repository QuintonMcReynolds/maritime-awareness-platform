"""Synthetic AIS position reports (JSON Lines). No real vessel data.

Deterministic for a given seed. Injects known defects and behaviors so every
quality rule and every detection is exercised:
  bad MMSI, out-of-range position, null island, speed > 102.2 kn, duplicate,
  a 2-hour AIS gap, a spoofed position jump, and an entry into the exercise area.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import UTC, datetime, timedelta

NAMES = ["ATLANTIC DAWN", "CAPE HENRY", "SEA FALCON", "NORFOLK STAR", "BLUE HERON",
         "IRON TIDE", "CHESAPEAKE", "OCEAN WARDEN", "GULF RUNNER", "NORTHERN LIGHT"]
TYPES = ["cargo", "tanker", "fishing", "passenger", "tug"]
FLAGS = {"338": "US", "366": "US", "636": "LR", "538": "MH", "355": "PA"}


def generate(n_vessels: int = 12, minutes: int = 360, step: int = 6, seed: int = 7,
             start: datetime | None = None) -> list[dict]:
    rng = random.Random(seed)
    start = start or datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
    out: list[dict] = []
    for v in range(n_vessels):
        mid = list(FLAGS)[v % len(FLAGS)]
        mmsi = f"{mid}{rng.randint(100000, 999999)}"
        lat, lon = 36.4 + rng.random() * 0.8, -76.0 + rng.random() * 0.6
        heading = rng.uniform(0, 360)
        sog = rng.uniform(6, 16)
        name, stype = NAMES[v % len(NAMES)], rng.choice(TYPES)
        for k in range(0, minutes, step):
            if v == 1 and 120 <= k < 240:          # vessel 1 goes dark for 2 hours
                continue
            ts = start + timedelta(minutes=k)
            dist_deg = sog * step / 60 / 60       # nm -> degrees (approx)
            lat += dist_deg * _cos(heading)
            lon += dist_deg * _sin(heading)
            heading = (heading + rng.uniform(-8, 8)) % 360
            rep_lat, rep_lon = lat, lon
            if v == 2 and k == 180:                # vessel 2: spoofed fix 200 nm away
                rep_lat, rep_lon = lat + 3.3, lon
            out.append({"mmsi": mmsi, "ts": ts.isoformat(), "lat": round(rep_lat, 5), "lon": round(rep_lon, 5),
                        "sog": round(sog, 1), "cog": round(heading, 1), "name": name, "ship_type": stype,
                        "flag": FLAGS[mid]})
        if v == 3:                                 # vessel 3 steams into the exercise area
            for k in range(6):
                out.append({"mmsi": mmsi, "ts": (start + timedelta(minutes=minutes + k * step)).isoformat(),
                            "lat": 36.6 + k * 0.05, "lon": -75.4, "sog": 12.0, "cog": 0.0,
                            "name": name, "ship_type": stype, "flag": FLAGS[mid]})

    t = (start + timedelta(minutes=30)).isoformat()
    out += [
        {"mmsi": "12345", "ts": t, "lat": 36.9, "lon": -75.9, "sog": 5, "cog": 10},           # mmsi_format
        {"mmsi": "999000111", "ts": t, "lat": 36.9, "lon": -75.9, "sog": 5, "cog": 10},       # mmsi_mid_range
        {"mmsi": "338000001", "ts": t, "lat": 95.0, "lon": -75.9, "sog": 5, "cog": 10},       # position_out_of_range
        {"mmsi": "338000002", "ts": t, "lat": 0, "lon": 0, "sog": 5, "cog": 10},              # position_null_island
        {"mmsi": "338000003", "ts": t, "lat": 36.9, "lon": -75.9, "sog": 140, "cog": 10},     # sog_out_of_range
        {"mmsi": "338000004", "ts": "not-a-date", "lat": 36.9, "lon": -75.9},                 # timestamp_unparseable
        dict(out[0]),                                                                          # duplicate
    ]
    return out


def _cos(deg: float) -> float:
    import math
    return math.cos(math.radians(deg))


def _sin(deg: float) -> float:
    import math
    return math.sin(math.radians(deg))


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "ais_sample.jsonl"
    with open(path, "w") as fh:
        for rec in generate():
            fh.write(json.dumps(rec) + "\n")
    print(f"wrote {path}")
