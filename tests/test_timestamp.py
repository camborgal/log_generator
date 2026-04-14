from __future__ import annotations

import json
import re

from log_generator.catalog import Sample
from log_generator.timestamp import rewrite_line


def test_unix_ms_field():
    s = Sample(
        id="x",
        path="p",
        format="json_lines",
        timestamp_strategy={"type": "unix_ms_field", "field": "timestamp"},
    )
    out = rewrite_line('{"timestamp":1,"k":"v"}', s)
    obj = json.loads(out)
    assert "timestamp" in obj
    assert isinstance(obj["timestamp"], int)
    assert obj["timestamp"] > 1_000_000_000_000


def test_regex_timestamp_apache():
    s = Sample(
        id="x",
        path="p",
        format="text",
        timestamp_strategy={
            "type": "regex_timestamp",
            "patterns": [r"\[\d{2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4}\]"],
            "render": "apache_combined_utc",
        },
    )
    line = '1.1.1.1 - - [10/Oct/2023:13:55:36 +0000] "GET / HTTP/1.1" 200 0'
    out = rewrite_line(line, s)
    assert "[10/Oct/2023" not in out
    assert re.search(r"\[\d{2}/[A-Za-z]{3}/\d{4}:", out)


def test_syslog_rfc5424():
    s = Sample(
        id="x",
        path="p",
        format="syslog_rfc5424",
        timestamp_strategy={"type": "syslog_rfc5424"},
    )
    line = "<14>1 2023-10-10T13:55:36.123Z web-01 app - - [x@1] hello"
    out = rewrite_line(line, s)
    assert "2023-10-10T13:55:36.123Z" not in out
    assert out.startswith("<14>1 ")
    assert "web-01" in out
