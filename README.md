# log_generator

Web UI and CLI to **generate log lines** with timestamps rewritten to “now,” and **send** them to Cribl Cloud (or any compatible receiver) over **HTTPS** or **Syslog (TLS)**.

**Sample catalog (v2):** the container/UI uses a **built-in library** of presets. Integration with the external `log_samples` Git repository is deferred; the CLI `sync` / `list` / `run` commands still support a checkout when you use `--local` or `samples.local_path`.

## Web UI (recommended)

```bash
pip install -e .
log-generator serve --port 8080
```

Open `http://127.0.0.1:8080`. You can:

- Pick presets from the **Sample library** and add them as **Active streams**
- Set **rate**, **burst**, **enabled**, and **loop** per stream
- Configure a single **Destination** (HTTPS or Syslog TLS), including **dry run** (print only)
- **Start** / **Stop** generation

State is persisted to `LOG_GENERATOR_STATE_PATH` (default: `./.log_generator_state.json`; in Docker: `/data/state.json`). That file is listed in `.gitignore` so UI changes are not committed. If you ever pointed the state file at `./state.json` or `./data/`, those paths are ignored too.

## Docker

```bash
docker compose up --build
```

Browse to `http://localhost:8080`. The compose file mounts a volume at `/data` so destination and stream configuration survive restarts.

Environment:

- `LOG_GENERATOR_STATE_PATH` — JSON state file path (default in image: `/data/state.json`)

## CLI (YAML + optional git checkout)

1. Copy [config.example.yaml](config.example.yaml) to `config.yaml` and set your Cribl ingestion URL and token (use environment variables such as `${CRIBL_HEC_TOKEN}` in YAML).
2. If you use the external repo: `log-generator sync` then `log-generator list`.
3. Run:

```bash
log-generator run --sample apache_combined_001 --dry-run --max-events 3
```

Use `--local /path/to/log_samples` to point at a git checkout without using the cache under `~/.cache/cribl-log-generator/log_samples`.

## Configuration (CLI YAML)

- **transport**: `https` or `syslog_tls`
- **samples.repo_url** / **samples.ref**: for `sync` only
- **https.body_mode**: `raw_line` | `ndjson_batch` | `hec_event`
- **syslog_tls**: `host`, `port` (often `6514`), optional `sni`, `ca_file`, `insecure_skip_verify` (lab only)

Match the **Source** type in Cribl (HEC-compatible HTTP, Raw HTTP, Syslog/TLS) to these settings.

## Security

Do not commit secrets. Prefer environment variables in YAML (`${VAR_NAME}`) or set headers in the UI (stored in state on disk—protect the state file).

**Git:** If a state file was committed before it was ignored, stop tracking it (keep the local file):

`git rm --cached --ignore-unmatch .log_generator_state.json state.json` then commit.

## License

MIT (add a LICENSE file if you need one for your org).
