"""Persisted UI / service state (JSON file)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import uuid4


def default_destination() -> dict[str, Any]:
    return {
        "transport": "https",
        "dry_run": True,
        "https": {
            "url": "",
            "method": "POST",
            "body_mode": "raw_line",
            "headers": {},
            "verify": True,
            "ca_bundle": "",
        },
        "syslog_tls": {
            "host": "",
            "port": 6514,
            "sni": "",
            "ca_file": "",
            "insecure_skip_verify": False,
        },
    }


@dataclass
class StreamState:
    id: str
    sample_id: str
    enabled: bool = True
    rate: float = 5.0
    burst: float = 1.0
    loop: bool = True
    label: str = ""

    @staticmethod
    def new(sample_id: str, *, rate: float = 5.0) -> StreamState:
        return StreamState(
            id=str(uuid4()),
            sample_id=sample_id,
            enabled=True,
            rate=rate,
            burst=1.0,
            loop=True,
            label="",
        )


@dataclass
class AppState:
    destination: dict[str, Any] = field(default_factory=default_destination)
    streams: list[StreamState] = field(default_factory=list)
    running: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "destination": self.destination,
            "streams": [asdict(s) for s in self.streams],
            "running": self.running,
        }

    @staticmethod
    def from_json(data: dict[str, Any]) -> AppState:
        base = default_destination()
        raw_dest = data.get("destination") if isinstance(data.get("destination"), dict) else {}
        dest = {
            "transport": str(raw_dest.get("transport", base["transport"])),
            "dry_run": bool(raw_dest.get("dry_run", base["dry_run"])),
            "https": {**base["https"], **(raw_dest.get("https") or {})},
            "syslog_tls": {**base["syslog_tls"], **(raw_dest.get("syslog_tls") or {})},
        }
        streams: list[StreamState] = []
        for row in data.get("streams") or []:
            if not isinstance(row, dict):
                continue
            streams.append(
                StreamState(
                    id=str(row["id"]),
                    sample_id=str(row["sample_id"]),
                    enabled=bool(row.get("enabled", True)),
                    rate=float(row.get("rate", 5.0)),
                    burst=float(row.get("burst", 1.0)),
                    loop=bool(row.get("loop", True)),
                    label=str(row.get("label") or ""),
                )
            )
        return AppState(
            destination=dest,
            streams=streams,
            running=False,
        )
