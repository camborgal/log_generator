from __future__ import annotations

import json
import time
from typing import Any

import httpx


def send_https(
    client: httpx.Client,
    *,
    url: str,
    method: str,
    headers: dict[str, str],
    body_mode: str,
    line: str,
    sample_format: str,
) -> None:
    m = method.upper()
    if body_mode == "raw_line":
        h = {"Content-Type": "text/plain; charset=utf-8", **headers}
        r = client.request(m, url, content=line.encode("utf-8"), headers=h)
        r.raise_for_status()
        return
    if body_mode == "ndjson_batch":
        h = {"Content-Type": "application/x-ndjson; charset=utf-8", **headers}
        r = client.request(m, url, content=(line + "\n").encode("utf-8"), headers=h)
        r.raise_for_status()
        return
    if body_mode == "hec_event":
        event: Any
        if sample_format == "json_lines":
            event = json.loads(line)
        else:
            event = line
        payload = {
            "time": time.time(),
            "host": "log-generator",
            "source": "log-generator",
            "event": event,
        }
        h = {"Content-Type": "application/json; charset=utf-8", **headers}
        r = client.request(m, url, content=json.dumps(payload).encode("utf-8"), headers=h)
        r.raise_for_status()
        return
    raise ValueError(f"Unknown https.body_mode: {body_mode}")
