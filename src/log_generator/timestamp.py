from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from .catalog import Sample


def _now_iso_ms_z() -> str:
    dt = datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _now_apache_combined_utc() -> str:
    dt = datetime.now(timezone.utc)
    return dt.strftime("[%d/%b/%Y:%H:%M:%S +0000]")


def rewrite_line(line: str, sample: Sample) -> str:
    strat = sample.timestamp_strategy
    stype = strat.get("type")
    if stype == "unix_ms_field":
        field = strat["field"]
        obj = json.loads(line)
        obj[field] = int(datetime.now(timezone.utc).timestamp() * 1000)
        return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    if stype == "iso8601_regex":
        patterns = strat.get("patterns") or [
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z"
        ]
        out = line
        rep = _now_iso_ms_z()
        for p in patterns:
            out = re.sub(p, rep, out, count=0)
        return out
    if stype == "regex_timestamp":
        patterns = strat.get("patterns") or []
        render = strat.get("render", "iso8601_ms_z")
        if render == "iso8601_ms_z":
            rep = _now_iso_ms_z()
        elif render == "apache_combined_utc":
            rep = _now_apache_combined_utc()
        else:
            raise ValueError(f"Unknown render: {render}")
        out = line
        for p in patterns:
            out = re.sub(p, rep, out, count=0)
        return out
    if stype == "syslog_rfc5424":
        return _rewrite_syslog_rfc5424(line)
    raise ValueError(f"Unknown timestamp strategy: {stype}")


_SYSLOG_HDR = re.compile(
    r"^(?P<pri><\d+>)(?P<ver>\d+)\s+(?P<ts>-|\d{4}-\d{2}-\d{2}T[^\s]+)\s+"
)


def _rewrite_syslog_rfc5424(line: str) -> str:
    m = _SYSLOG_HDR.match(line)
    if not m:
        return line
    ts_new = _now_iso_ms_z()
    start, end = m.span("ts")
    return line[:start] + ts_new + line[end:]
