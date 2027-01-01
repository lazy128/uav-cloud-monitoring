from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from app.main import app, settings


@pytest.fixture
def roles(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_OPERATOR", True)
    for role in ("OPERATOR", "PILOT", "ARCHIVIST"):
        monkeypatch.setattr(settings, role + "_TOKEN", role[0] * 48)
    archive = SimpleNamespace(archive_flight_log=lambda uid: {"uav_id": uid})
    monkeypatch.setattr(app.state, "container", SimpleNamespace(settings=settings, archive_service=archive), raising=False)
    return TestClient(app)


@pytest.mark.parametrize("role,command,archive", [
    ("P", 422, 403), ("A", 403, 200), ("O", 422, 200), ("X", 401, 401)
])
def test_scope(roles, role, command, archive):
    headers = {"Authorization": "Bearer " + role * 48}
    for route in ["/api/uavs/UAV-01/command", "/api/swarm/commands"]:
        assert roles.post(route, headers=headers, json={}).status_code == command
    assert roles.post("/api/logs/archive/UAV-01", headers=headers).status_code == archive


def test_invalid_configuration_fails_closed(roles, monkeypatch):
    for invalid in ("short", "P" * 48, " " * 48):
        monkeypatch.setattr(settings, "ARCHIVIST_TOKEN", invalid)
        assert roles.post("/api/logs/archive/UAV-01").status_code == 503
