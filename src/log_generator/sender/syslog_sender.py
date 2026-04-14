from __future__ import annotations

import socket
import ssl
from pathlib import Path


def send_syslog_tls(
    *,
    host: str,
    port: int,
    message: bytes,
    sni: str | None,
    ca_file: str | None,
    insecure_skip_verify: bool,
) -> None:
    ctx = ssl.create_default_context()
    if ca_file:
        ctx.load_verify_locations(cafile=str(Path(ca_file).expanduser()))
    if insecure_skip_verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    server_hostname = sni or host
    raw = socket.create_connection((host, port), timeout=30)
    try:
        tls = ctx.wrap_socket(raw, server_hostname=server_hostname)
        try:
            tls.sendall(message)
        finally:
            tls.close()
    finally:
        raw.close()
