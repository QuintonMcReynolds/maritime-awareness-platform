"""Secrets come from files (Kubernetes CSI mounts) first, then env vars (local dev).

`NAME_FILE=/mnt/secrets/x` wins over `NAME`, so secrets never have to sit in a
process environment (where crash dumps and /proc/<pid>/environ can expose them).
"""

from __future__ import annotations

import os
from pathlib import Path


def secret(name: str) -> str | None:
    path = os.environ.get(f"{name}_FILE")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    return os.environ.get(name)
