from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.main import app, settings


@pytest.mark.parametrize("path", [
    "/api/uavs/UAV-01/command", "/api/swarm/commands", "/api/logs/archive/UAV-01"
])
def test_operator_boundary(monkeypatch, path):
    client = TestClient(app)
    monkeypatch.setattr(settings, "REQUIRE_OPERATOR", True)
    monkeypatch.setattr(settings, "OPERATOR_TOKEN", None)
    assert client.post(path, json={}).status_code == 503
    monkeypatch.setattr(settings, "OPERATOR_TOKEN", "x" * 48)
    assert client.post(path, json={}).status_code == 401
    assert client.post(path, json={}, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_authorized_command_reaches_schema_validation(monkeypatch):
    monkeypatch.setattr(settings, "OPERATOR_TOKEN", "x" * 48)
    client = TestClient(app)
    monkeypatch.setattr(app.state, "container", SimpleNamespace(settings=settings), raising=False)
    assert client.get("/health/live").status_code == 200
    response = client.post("/api/uavs/UAV-01/command", json={},
                           headers={"Authorization": "Bearer " + "x" * 48})
    assert response.status_code == 422
