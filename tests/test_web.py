from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_and_library(monkeypatch, tmp_path):
    monkeypatch.setenv("LOG_GENERATOR_STATE_PATH", str(tmp_path / "state.json"))
    from log_generator.web_app import app

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        r = client.get("/api/library/samples")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)
        assert any(s["id"] == "apache_combined_001" for s in data)
