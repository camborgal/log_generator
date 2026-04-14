"""Built-in log samples (no external repo). Replace or extend when log_samples integration returns."""

from __future__ import annotations

from dataclasses import dataclass

from .catalog import Sample


@dataclass(frozen=True)
class BuiltinDataset:
    sample: Sample
    lines: tuple[str, ...]


def _ds(
    sample: Sample,
    lines: tuple[str, ...],
) -> BuiltinDataset:
    return BuiltinDataset(sample=sample, lines=lines)


# Synthetic path for catalog compatibility (not read from disk).
_BUILTIN = "builtin://"


BUILTIN_DATASETS: tuple[BuiltinDataset, ...] = (
    _ds(
        Sample(
            id="apache_combined_001",
            path=f"{_BUILTIN}/apache_combined.log",
            format="text",
            timestamp_strategy={
                "type": "regex_timestamp",
                "patterns": [
                    r"\[\d{2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4}\]"
                ],
                "render": "apache_combined_utc",
            },
            description="Apache combined log lines.",
            tags=("web", "apache"),
        ),
        (
            '192.0.2.10 - - [10/Oct/2023:13:55:36 +0000] "GET /api/health HTTP/1.1" 200 42 "-" "curl/8.4.0"',
            '198.51.100.2 - - [10/Oct/2023:13:56:01 +0000] "POST /login HTTP/1.1" 401 128 "-" "Mozilla/5.0"',
        ),
    ),
    _ds(
        Sample(
            id="auth_json_unix_ms_001",
            path=f"{_BUILTIN}/app_login.jsonl",
            format="json_lines",
            timestamp_strategy={"type": "unix_ms_field", "field": "timestamp"},
            description="NDJSON with unix ms timestamp field.",
            tags=("auth", "json"),
        ),
        (
            '{"timestamp":1696946136000,"event":"login_failure","user":"jdoe","ip":"203.0.113.5"}',
            '{"timestamp":1696946142000,"event":"login_success","user":"alice","ip":"198.51.100.10","mfa":true}',
        ),
    ),
    _ds(
        Sample(
            id="syslog_rfc5424_001",
            path=f"{_BUILTIN}/app_rfc5424.log",
            format="syslog_rfc5424",
            timestamp_strategy={"type": "syslog_rfc5424"},
            description="RFC 5424 syslog lines.",
            tags=("syslog", "rfc5424"),
        ),
        (
            "<14>1 2023-10-10T13:55:36.123Z web-01 app - - [origin@32473] session=start user=jdoe",
            "<14>1 - web-01 app - - [origin@32473] session=end user=jdoe",
        ),
    ),
)

_BY_ID: dict[str, BuiltinDataset] = {d.sample.id: d for d in BUILTIN_DATASETS}


def list_builtin_ids() -> list[str]:
    return [d.sample.id for d in BUILTIN_DATASETS]


def get_builtin(sample_id: str) -> BuiltinDataset:
    if sample_id not in _BY_ID:
        raise KeyError(sample_id)
    return _BY_ID[sample_id]
