"""Unit tests for Prometheus metrics and WorkerHealthHandler /metrics endpoint."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time
import urllib.request
from http.server import HTTPServer

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.adapters.inbound.metrics import prometheus as metrics_module
from app.adapters.inbound.mqtt.consumer import MQTTConsumer
from app.adapters.outbound.timescale_writer import TimescaleBatchWriter
from app.application.collision_guard import CollisionGuardService
from app.application.telemetry_service import TelemetryService
from app.worker import WorkerHealthHandler


def test_telemetry_service_updates_geofence_and_drop_metrics():
    class FakeStore:
        def save_telemetry_hot(self, **kwargs):
            pass

    class FullWriter:
        queue_size = 10000

        def enqueue(self, record):
            return False

    metrics = metrics_module.PrometheusMetrics()
    svc = TelemetryService(
        state_store=FakeStore(),  # type: ignore[arg-type]
        metrics=metrics,
        safety_center_lat=10.7725,
        safety_center_lon=106.6578,
        safety_radius_km=1.2,
        latest_ttl_seconds=300,
        fleet_ttl_seconds=300,
        ts_writer=FullWriter(),  # type: ignore[arg-type]
    )
    consumer = MQTTConsumer(svc)

    before_rx = metrics_module.TELEMETRY_MESSAGES_TOTAL.labels(uav_id="UAV-METRIC-1")._value.get()
    before_geo = metrics_module.GEOFENCE_WARNINGS_TOTAL.labels(uav_id="UAV-METRIC-1")._value.get()
    before_drop = metrics_module.TELEMETRY_DROPPED_TOTAL.labels(reason="queue_full")._value.get()

    payload = json.dumps({
        "uav_id": "UAV-METRIC-1",
        "lat": 10.85,
        "lon": 106.75,
        "alt": 60.0,
        "speed": 30.0,
        "battery": 90.0,
        "timestamp": time.time(),
    }).encode("utf-8")
    msg = type("Msg", (), {"topic": "uav/UAV-METRIC-1/telemetry", "payload": payload})()
    consumer._on_message(None, None, msg)

    assert metrics_module.TELEMETRY_MESSAGES_TOTAL.labels(uav_id="UAV-METRIC-1")._value.get() == before_rx + 1
    assert metrics_module.GEOFENCE_WARNINGS_TOTAL.labels(uav_id="UAV-METRIC-1")._value.get() == before_geo + 1
    assert metrics_module.TELEMETRY_DROPPED_TOTAL.labels(reason="queue_full")._value.get() == before_drop + 1


def test_batch_writer_records_latency_and_queue_size():
    class FakeCopy:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write_row(self, row):
            pass

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def copy(self, sql):
            return FakeCopy()

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return FakeCursor()

        def commit(self):
            pass

    class FakePool:
        def connection(self):
            return FakeConn()

    class FakeRepo:
        def get_pool(self):
            return FakePool()

    metrics = metrics_module.PrometheusMetrics()
    writer = TimescaleBatchWriter(
        FakeRepo(),  # type: ignore[arg-type]
        metrics,
        max_queue_size=2,
        batch_size=2,
        flush_interval=0.1,
    )
    before_count = metrics_module.TIMESCALE_BATCH_WRITE_SECONDS._sum.get()
    assert writer.enqueue({"uav_id": "U1", "lat": 10.7, "lon": 106.6, "alt": 50.0}) is True
    assert writer.enqueue({"uav_id": "U1", "lat": 10.7, "lon": 106.6, "alt": 50.0}) is True
    assert writer.enqueue({"uav_id": "U1", "lat": 10.7, "lon": 106.6, "alt": 50.0}) is False

    writer.start()
    writer.stop(timeout=2.0)
    assert metrics_module.TIMESCALE_BATCH_WRITE_SECONDS._sum.get() >= before_count
    assert metrics_module.TIMESCALE_QUEUE_SIZE._value.get() == 0


def test_collision_avoidance_metric_and_worker_metrics_endpoint():
    class FakeStore:
        def get_active_uav_ids(self, ttl):
            return ["UAV-01", "UAV-02"]

        def get_latest_states(self, ids):
            return {
                "UAV-01": {"lat": "10.7725", "lon": "106.6578", "alt": "60.0"},
                "UAV-02": {"lat": "10.7726", "lon": "106.6578", "alt": "65.0"},
            }

    class FakePub:
        def publish_command(self, topic, payload, qos=1):
            pass

    metrics = metrics_module.PrometheusMetrics()
    before = metrics_module.COLLISION_AVOIDANCE_TOTAL._value.get()
    guard = CollisionGuardService(FakeStore(), FakePub(), metrics)  # type: ignore[arg-type]
    triggered = guard.scan_once(now=1000.0)
    assert len(triggered) == 1
    assert metrics_module.COLLISION_AVOIDANCE_TOTAL._value.get() == before + 1

    server = HTTPServer(("127.0.0.1", 0), WorkerHealthHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=2) as resp:
            body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "uav_collision_avoidance_total" in body
    finally:
        server.shutdown()


def test_grafana_dashboard_and_aws_terraform_are_valid():
    dash = json.loads((REPO_ROOT / "infra/monitoring/grafana/dashboards/uav-cloud-overview.json").read_text())
    assert "panels" in dash and len(dash["panels"]) >= 4
    ecs_tf = (REPO_ROOT / "infra/terraform/ecs.tf").read_text()
    assert "uav-backend-api" in ecs_tf and "uav-backend-worker" in ecs_tf
