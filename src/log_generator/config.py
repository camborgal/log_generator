from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

DEFAULT_SAMPLES_REPO = "https://github.com/camborgal/log_samples.git"
DEFAULT_CACHE = Path.home() / ".cache" / "cribl-log-generator" / "log_samples"


def expand_env(value: Any) -> Any:
    if isinstance(value, str):

        def repl(m: re.Match[str]) -> str:
            key = m.group(1)
            return os.environ.get(key, "")

        return re.sub(r"\$\{([^}]+)\}", repl, value)
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    return value


def load_config(path: Path | None) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if path and path.is_file():
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    data = expand_env(data)
    samples = data.setdefault("samples", {})
    samples.setdefault("repo_url", DEFAULT_SAMPLES_REPO)
    samples.setdefault("ref", "main")
    samples.setdefault("local_path", "")
    transport = data.setdefault("transport", "https")
    if transport not in ("https", "syslog_tls"):
        raise ValueError(f"Invalid transport: {transport}")
    https = data.setdefault("https", {})
    https.setdefault("method", "POST")
    https.setdefault("body_mode", "raw_line")
    https.setdefault("headers", {})
    https.setdefault("verify", True)
    syslog = data.setdefault("syslog_tls", {})
    syslog.setdefault("port", 6514)
    syslog.setdefault("tls", True)
    syslog.setdefault("insecure_skip_verify", False)
    syslog.setdefault("sni", "")
    syslog.setdefault("ca_file", "")
    return data
