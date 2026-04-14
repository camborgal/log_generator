"""FastAPI web UI and REST API."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .builtin_catalog import BUILTIN_DATASETS, get_builtin
from .generator_service import GeneratorService

STATIC_DIR = Path(__file__).resolve().parent / "static"


def get_service(request: Request) -> GeneratorService:
    s = getattr(request.app.state, "generator", None)
    if s is None:
        raise RuntimeError("Generator service not initialized")
    return s


@asynccontextmanager
async def lifespan(app: FastAPI):
    raw = os.environ.get("LOG_GENERATOR_STATE_PATH", "").strip()
    state_path = Path(raw) if raw else Path.cwd() / ".log_generator_state.json"
    svc = GeneratorService(state_path)
    svc.load()
    app.state.generator = svc
    yield
    svc.stop()
    svc.save()


app = FastAPI(title="Log Generator", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/library/samples")
def library_list() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ds in BUILTIN_DATASETS:
        s = ds.sample
        line0 = ds.lines[0]
        preview = line0[:200] + ("…" if len(line0) > 200 else "")
        out.append(
            {
                "id": s.id,
                "description": s.description,
                "tags": list(s.tags),
                "format": s.format,
                "line_count": len(ds.lines),
                "preview": preview,
            }
        )
    return out


@app.get("/api/library/samples/{sample_id}")
def library_get(sample_id: str) -> dict[str, Any]:
    try:
        ds = get_builtin(sample_id)
    except KeyError as e:
        raise HTTPException(404, "Unknown sample") from e
    s = ds.sample
    return {
        "id": s.id,
        "description": s.description,
        "tags": list(s.tags),
        "format": s.format,
        "lines": list(ds.lines),
    }


@app.get("/api/state")
def get_state(request: Request) -> dict[str, Any]:
    svc = get_service(request)
    snap = svc.snapshot()
    snap["state_path"] = str(svc.state_path) if svc.state_path else ""
    return snap


@app.put("/api/destination")
async def put_destination(request: Request, body: dict[str, Any]) -> dict[str, str]:
    get_service(request).set_destination(body)
    return {"status": "ok"}


@app.post("/api/streams")
async def post_stream(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    sample_id = str(body.get("sample_id") or "")
    if not sample_id:
        raise HTTPException(400, "sample_id required")
    try:
        get_builtin(sample_id)
    except KeyError as e:
        raise HTTPException(400, "Unknown sample_id") from e
    rate = float(body.get("rate", 5.0))
    burst = float(body.get("burst", 1.0))
    loop = bool(body.get("loop", True))
    st = get_service(request).add_stream(sample_id, rate=rate, burst=burst, loop=loop)
    return {
        "id": st.id,
        "sample_id": st.sample_id,
        "enabled": st.enabled,
        "rate": st.rate,
        "burst": st.burst,
        "loop": st.loop,
        "label": st.label,
    }


@app.patch("/api/streams/{stream_id}")
async def patch_stream(request: Request, stream_id: str, body: dict[str, Any]) -> dict[str, Any]:
    fields = {k: body[k] for k in ("enabled", "rate", "burst", "loop", "label") if k in body}
    st = get_service(request).update_stream(stream_id, **fields)
    if not st:
        raise HTTPException(404, "Stream not found")
    return {
        "id": st.id,
        "sample_id": st.sample_id,
        "enabled": st.enabled,
        "rate": st.rate,
        "burst": st.burst,
        "loop": st.loop,
        "label": st.label,
    }


@app.delete("/api/streams/{stream_id}")
async def delete_stream(request: Request, stream_id: str) -> dict[str, str]:
    if not get_service(request).remove_stream(stream_id):
        raise HTTPException(404, "Stream not found")
    return {"status": "ok"}


@app.post("/api/control/start")
def control_start(request: Request) -> dict[str, Any]:
    get_service(request).start()
    return get_service(request).snapshot()


@app.post("/api/control/stop")
def control_stop(request: Request) -> dict[str, Any]:
    get_service(request).stop()
    return get_service(request).snapshot()


if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(STATIC_DIR)), name="assets")


@app.get("/")
def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        return JSONResponse({"error": "UI not found"}, status_code=500)
    return FileResponse(index_path)
