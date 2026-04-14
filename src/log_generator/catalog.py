from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Sample:
    id: str
    path: str
    format: str
    timestamp_strategy: dict[str, Any]
    description: str = ""
    tags: tuple[str, ...] = ()


def load_catalog(samples_root: Path) -> tuple[int, list[Sample]]:
    catalog_path = samples_root / "catalog.json"
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    version = int(raw.get("version", 1))
    out: list[Sample] = []
    for row in raw.get("samples", []):
        tags = tuple(row.get("tags") or [])
        out.append(
            Sample(
                id=row["id"],
                path=row["path"],
                format=row["format"],
                timestamp_strategy=dict(row["timestamp_strategy"]),
                description=str(row.get("description") or ""),
                tags=tags,
            )
        )
    return version, out


def find_sample(samples: list[Sample], sample_id: str) -> Sample | None:
    for s in samples:
        if s.id == sample_id:
            return s
    return None


def filter_by_tag(samples: list[Sample], tag: str) -> list[Sample]:
    return [s for s in samples if tag in s.tags]
