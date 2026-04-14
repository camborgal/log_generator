"""Background log generation coordinated with UI state."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

from .builtin_catalog import get_builtin
from .config import expand_env
from .rate import TokenBucket
from .sender.https_sender import send_https
from .sender.syslog_sender import send_syslog_tls
from .state_models import AppState, StreamState, default_destination
from .timestamp import rewrite_line


class GeneratorService:
    def __init__(self, state_path: Path | None) -> None:
        self._state_path = state_path
        self._lock = threading.RLock()
        self._state = AppState(destination=default_destination(), streams=[], running=False)
        self._stop_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._counters: defaultdict[str, int] = defaultdict(int)
        self._started_at: float | None = None

    @property
    def state_path(self) -> Path | None:
        return self._state_path

    def load(self) -> None:
        if not self._state_path or not self._state_path.is_file():
            return
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
            with self._lock:
                self._state = AppState.from_json(raw)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            pass

    def _save_unlocked(self) -> None:
        if not self._state_path:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = self._state.to_json()
        payload["running"] = False
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self._state_path)

    def save(self) -> None:
        with self._lock:
            self._save_unlocked()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            out = self._state.to_json()
            out["counters"] = dict(self._counters)
            out["started_at"] = self._started_at
            return out

    def set_destination(self, destination: dict[str, Any]) -> None:
        base = default_destination()
        merged = {
            "transport": str(destination.get("transport", base["transport"])),
            "dry_run": bool(destination.get("dry_run", base["dry_run"])),
            "https": {**base["https"], **(destination.get("https") or {})},
            "syslog_tls": {**base["syslog_tls"], **(destination.get("syslog_tls") or {})},
        }
        merged = expand_env(merged)
        with self._lock:
            self._state.destination = merged
            self._save_unlocked()
            self._restart_workers_if_running_unlocked()

    def _restart_workers_if_running_unlocked(self) -> None:
        if not self._state.running:
            return
        self._stop_all_workers_unlocked()
        self._counters.clear()
        for st in self._state.streams:
            if st.enabled:
                self._spawn_worker_unlocked(st)

    def add_stream(
        self,
        sample_id: str,
        *,
        rate: float = 5.0,
        burst: float = 1.0,
        loop: bool = True,
    ) -> StreamState:
        get_builtin(sample_id)
        st = StreamState.new(sample_id, rate=rate)
        st.burst = burst
        st.loop = loop
        with self._lock:
            self._state.streams.append(st)
            self._save_unlocked()
            if self._state.running and st.enabled:
                self._spawn_worker_unlocked(st)
        return st

    def update_stream(self, stream_id: str, **fields: Any) -> StreamState | None:
        with self._lock:
            for s in self._state.streams:
                if s.id == stream_id:
                    if "enabled" in fields:
                        s.enabled = bool(fields["enabled"])
                    if "rate" in fields:
                        s.rate = float(fields["rate"])
                    if "burst" in fields:
                        s.burst = float(fields["burst"])
                    if "loop" in fields:
                        s.loop = bool(fields["loop"])
                    if "label" in fields:
                        s.label = str(fields["label"] or "")
                    self._save_unlocked()
                    self._restart_workers_if_running_unlocked()
                    return s
        return None

    def remove_stream(self, stream_id: str) -> bool:
        with self._lock:
            before = len(self._state.streams)
            self._state.streams = [s for s in self._state.streams if s.id != stream_id]
            if len(self._state.streams) < before:
                self._save_unlocked()
                self._restart_workers_if_running_unlocked()
                return True
        return False

    def stop(self) -> None:
        with self._lock:
            self._stop_all_workers_unlocked()
            self._state.running = False
            self._started_at = None
            self._save_unlocked()

    def start(self) -> None:
        with self._lock:
            if self._state.running:
                return
            self._state.running = True
            self._started_at = time.time()
            self._counters.clear()
            for st in self._state.streams:
                if st.enabled:
                    self._spawn_worker_unlocked(st)
            self._save_unlocked()

    def _stop_all_workers_unlocked(self) -> None:
        for ev in self._stop_events.values():
            ev.set()
        for t in self._threads.values():
            t.join(timeout=5.0)
        self._stop_events.clear()
        self._threads.clear()

    def _spawn_worker_unlocked(self, st: StreamState) -> None:
        if st.id in self._threads:
            return
        stop = threading.Event()
        self._stop_events[st.id] = stop
        t = threading.Thread(
            target=self._run_stream,
            args=(st.id, stop),
            name=f"log-gen-{st.id[:8]}",
            daemon=True,
        )
        self._threads[st.id] = t
        t.start()

    def _run_stream(self, stream_id: str, stop: threading.Event) -> None:
        cfg_snapshot: dict[str, Any] | None = None
        sample_meta: Any = None
        lines: tuple[str, ...] = ()
        st_ref: StreamState | None = None
        with self._lock:
            for st in self._state.streams:
                if st.id == stream_id:
                    st_ref = st
                    break
            if not st_ref:
                return
            try:
                ds = get_builtin(st_ref.sample_id)
            except KeyError:
                return
            sample_meta = ds.sample
            lines = ds.lines
            cfg_snapshot = dict(self._state.destination)

        transport = str(cfg_snapshot.get("transport") or "https")
        dry_run = bool(cfg_snapshot.get("dry_run", True))

        line_iter: Any
        if st_ref.loop:
            from itertools import cycle

            line_iter = cycle(lines)
        else:
            line_iter = iter(lines)

        bucket = TokenBucket(st_ref.rate, st_ref.burst)

        if transport == "https":
            hcfg = dict(cfg_snapshot.get("https") or {})
            url = str(hcfg.get("url") or "")
            method = str(hcfg.get("method") or "POST")
            headers = {str(k): str(v) for k, v in (hcfg.get("headers") or {}).items()}
            body_mode = str(hcfg.get("body_mode") or "raw_line")
            verify: bool | str = bool(hcfg.get("verify", True))
            ca_bundle = str(hcfg.get("ca_bundle") or "").strip()
            if ca_bundle:
                verify = ca_bundle
            client = httpx.Client(timeout=60.0, verify=verify)
            try:
                while not stop.is_set():
                    try:
                        line = next(line_iter)
                    except StopIteration:
                        break
                    bucket.take(1.0)
                    out = rewrite_line(line, sample_meta)
                    if dry_run:
                        print(out, flush=True)
                    else:
                        if not url:
                            time.sleep(0.5)
                            continue
                        send_https(
                            client,
                            url=url,
                            method=method,
                            headers=headers,
                            body_mode=body_mode,
                            line=out,
                            sample_format=sample_meta.format,
                        )
                    with self._lock:
                        self._counters[stream_id] += 1
            finally:
                client.close()
        elif transport == "syslog_tls":
            scfg = dict(cfg_snapshot.get("syslog_tls") or {})
            host = str(scfg.get("host") or "")
            port = int(scfg.get("port") or 6514)
            sni = str(scfg.get("sni") or "") or None
            ca_file = str(scfg.get("ca_file") or "") or None
            insecure = bool(scfg.get("insecure_skip_verify", False))
            while not stop.is_set():
                try:
                    line = next(line_iter)
                except StopIteration:
                    break
                bucket.take(1.0)
                out = rewrite_line(line, sample_meta)
                msg = out.encode("utf-8")
                if not msg.endswith(b"\n"):
                    msg += b"\n"
                if dry_run:
                    sys.stdout.buffer.write(msg)
                    sys.stdout.buffer.flush()
                else:
                    if not host:
                        time.sleep(0.5)
                        continue
                    send_syslog_tls(
                        host=host,
                        port=port,
                        message=msg,
                        sni=sni,
                        ca_file=ca_file,
                        insecure_skip_verify=insecure,
                    )
                with self._lock:
                    self._counters[stream_id] += 1

    def restart_workers(self) -> None:
        """Apply destination / stream changes while running: stop and start enabled streams."""
        with self._lock:
            if not self._state.running:
                return
            self._stop_all_workers_unlocked()
            self._counters.clear()
            for st in self._state.streams:
                if st.enabled:
                    self._spawn_worker_unlocked(st)
