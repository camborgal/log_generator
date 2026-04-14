from __future__ import annotations

import itertools
import os
import sys
from pathlib import Path
from typing import Any, Iterator

import httpx
import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .catalog import filter_by_tag, find_sample, load_catalog
from .config import DEFAULT_CACHE, load_config
from .rate import TokenBucket
from .sender.https_sender import send_https
from .sender.syslog_sender import send_syslog_tls
from .sync_samples import GitError, sync_samples_repo
from .timestamp import rewrite_line

app = typer.Typer(
    invoke_without_command=True,
    add_completion=False,
)

console = Console(stderr=True)


def _samples_root(cfg: dict[str, Any], local_override: Path | None) -> Path:
    if local_override is not None:
        return local_override.expanduser().resolve()
    lp = (cfg.get("samples") or {}).get("local_path") or ""
    if str(lp).strip():
        return Path(str(lp)).expanduser().resolve()
    return DEFAULT_CACHE.expanduser().resolve()


def _pick_sample(_cfg: dict[str, Any], root: Path, sample_id: str | None, tag: str | None):
    _, samples = load_catalog(root)
    if sample_id:
        s = find_sample(samples, sample_id)
        if not s:
            console.print(f"[red]Unknown sample id:[/red] {sample_id}")
            raise typer.Exit(2)
        return s
    if tag:
        matches = filter_by_tag(samples, tag)
        if not matches:
            console.print(f"[red]No samples with tag:[/red] {tag}")
            raise typer.Exit(2)
        if len(matches) > 1:
            ids = ", ".join(sorted(m.id for m in matches))
            console.print(
                f"[red]Multiple samples match tag[/red] {tag!r}: {ids}. Pass --sample."
            )
            raise typer.Exit(2)
        return matches[0]
    console.print("[red]Pass --sample or --tag (unique).[/red]")
    raise typer.Exit(2)


@app.callback()
def _main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        help="Print version and exit.",
        is_eager=True,
    ),
):
    if version:
        console.print(__version__)
        raise typer.Exit(0)
    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())
        raise typer.Exit(0)


@app.command()
def sync(
    config: Path | None = typer.Option(None, "--config", "-c", help="YAML config path."),
    ref: str | None = typer.Option(None, "--ref", help="Git ref (branch or tag). Overrides config."),
    local: Path | None = typer.Option(None, "--local", help="Use this directory instead of cloning."),
):
    """Clone or update the log_samples repository."""
    cfg = load_config(config)
    samples_cfg = cfg.get("samples") or {}
    repo_url = str(samples_cfg.get("repo_url"))
    git_ref = ref or str(samples_cfg.get("ref") or "main")
    dest = _samples_root(cfg, local)
    try:
        sync_samples_repo(repo_url, git_ref, dest)
    except GitError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e
    console.print(f"Samples ready at [green]{dest}[/green] @ [cyan]{git_ref}[/cyan]")


@app.command("list")
def list_samples(
    config: Path | None = typer.Option(None, "--config", "-c"),
    local: Path | None = typer.Option(None, "--local"),
):
    """List catalog entries from the local samples checkout."""
    cfg = load_config(config)
    root = _samples_root(cfg, local)
    if not (root / "catalog.json").is_file():
        console.print(
            f"[red]No catalog at {root}. Run `log-generator sync` first or set samples.local_path.[/red]"
        )
        raise typer.Exit(1)
    _, samples = load_catalog(root)
    table = Table(title="log_samples catalog")
    table.add_column("id", style="cyan")
    table.add_column("tags")
    table.add_column("description")
    for s in sorted(samples, key=lambda x: x.id):
        table.add_row(s.id, ",".join(s.tags), s.description)
    console.print(table)


@app.command()
def run(
    sample: str | None = typer.Option(None, "--sample", "-s", help="Catalog sample id."),
    tag: str | None = typer.Option(None, "--tag", "-t", help="Select unique sample by tag."),
    rate: float = typer.Option(10.0, "--rate", "-r", help="Events per second."),
    burst: float = typer.Option(1.0, "--burst", "-b", help="Burst multiplier for token bucket."),
    loop_events: bool = typer.Option(True, "--loop/--no-loop", help="Repeat file lines."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print to stdout instead of sending."),
    max_events: int | None = typer.Option(None, "--max-events", help="Stop after N events."),
    config: Path | None = typer.Option(None, "--config", "-c"),
    local: Path | None = typer.Option(None, "--local"),
):
    """Rewrite timestamps and send sample lines at the configured rate."""
    cfg = load_config(config)
    root = _samples_root(cfg, local)
    if not (root / "catalog.json").is_file():
        console.print(
            f"[red]No catalog at {root}. Run `log-generator sync` first or set samples.local_path.[/red]"
        )
        raise typer.Exit(1)

    s = _pick_sample(cfg, root, sample, tag)
    path = root / s.path
    if not path.is_file():
        console.print(f"[red]Missing sample file:[/red] {path}")
        raise typer.Exit(1)

    raw_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not raw_lines:
        console.print("[red]Sample file is empty.[/red]")
        raise typer.Exit(1)

    bucket = TokenBucket(rate, burst)
    transport = cfg.get("transport") or "https"
    sent = 0
    line_iter: Iterator[str] = (
        itertools.cycle(raw_lines) if loop_events else iter(raw_lines)
    )

    if transport == "https":
        hcfg = cfg.get("https") or {}
        url = str(hcfg.get("url") or "")
        if not url and not dry_run:
            console.print("[red]https.url is required unless using --dry-run.[/red]")
            raise typer.Exit(1)
        method = str(hcfg.get("method") or "POST")
        headers = {str(k): str(v) for k, v in (hcfg.get("headers") or {}).items()}
        body_mode = str(hcfg.get("body_mode") or "raw_line")
        verify: bool | str = bool(hcfg.get("verify", True))
        ca_bundle = str(hcfg.get("ca_bundle") or "").strip()
        if ca_bundle:
            verify = ca_bundle

        with httpx.Client(timeout=60.0, verify=verify) as client:
            while True:
                try:
                    line = next(line_iter)  # type: ignore[arg-type]
                except StopIteration:
                    break
                bucket.take(1.0)
                out = rewrite_line(line, s)
                if dry_run:
                    print(out)
                else:
                    send_https(
                        client,
                        url=url,
                        method=method,
                        headers=headers,
                        body_mode=body_mode,
                        line=out,
                        sample_format=s.format,
                    )
                sent += 1
                if max_events is not None and sent >= max_events:
                    break
    elif transport == "syslog_tls":
        scfg = cfg.get("syslog_tls") or {}
        host = str(scfg.get("host") or "")
        if not host and not dry_run:
            console.print("[red]syslog_tls.host is required unless using --dry-run.[/red]")
            raise typer.Exit(1)
        port = int(scfg.get("port") or 6514)
        sni = str(scfg.get("sni") or "") or None
        ca_file = str(scfg.get("ca_file") or "") or None
        insecure = bool(scfg.get("insecure_skip_verify", False))
        while True:
            try:
                line = next(line_iter)  # type: ignore[arg-type]
            except StopIteration:
                break
            bucket.take(1.0)
            out = rewrite_line(line, s)
            msg = out.encode("utf-8")
            if not msg.endswith(b"\n"):
                msg += b"\n"
            if dry_run:
                sys.stdout.buffer.write(msg)
                sys.stdout.buffer.flush()
            else:
                send_syslog_tls(
                    host=host,
                    port=port,
                    message=msg,
                    sni=sni,
                    ca_file=ca_file,
                    insecure_skip_verify=insecure,
                )
            sent += 1
            if max_events is not None and sent >= max_events:
                break
    else:
        console.print(f"[red]Unknown transport:[/red] {transport}")
        raise typer.Exit(2)


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", help="Bind address."),
    port: int = typer.Option(8080, "--port", "-p", help="HTTP port for the web UI."),
    state_path: Path | None = typer.Option(
        None,
        "--state-path",
        help="JSON state file (default: .log_generator_state.json or LOG_GENERATOR_STATE_PATH).",
    ),
):
    """Run the web UI (REST API + browser console)."""
    import uvicorn

    if state_path is not None:
        os.environ["LOG_GENERATOR_STATE_PATH"] = str(state_path.expanduser().resolve())
    elif "LOG_GENERATOR_STATE_PATH" not in os.environ:
        os.environ["LOG_GENERATOR_STATE_PATH"] = str(Path.cwd() / ".log_generator_state.json")

    uvicorn.run(
        "log_generator.web_app:app",
        host=host,
        port=port,
        reload=False,
        factory=False,
    )


if __name__ == "__main__":
    app()
