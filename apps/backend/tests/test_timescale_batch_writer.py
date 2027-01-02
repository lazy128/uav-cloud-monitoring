"""Unit tests for TimescaleBatchWriter, TimescaleRepository, and 3-tier API fallback."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as main_module
from app.adapters.inbound.metrics.prometheus import PrometheusMetrics
from app.adapters.outbound.redis_store import RedisStateStore
from app.adapters.outbound.timescale_repo import TimescaleRepository
from app.adapters.outbound.timescale_writer import TimescaleBatchWriter
from app.application.archive_service import ArchiveService
from app.application.fleet_service import FleetService
from app.application.swarm_service import SwarmService
from app.bootstrap import ApiContainer
from app.config.settings import Settings


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self._conn = conn
        self._last_sql = ""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self._last_sql = sql
        self._conn.executed.append((sql, params))

    def fetchone(self):
        if "COUNT(*)" in self._last_sql:
            return (len(self._conn.rows), 1000.0, 2000.0)
        return (1,)

    def fetchall(self):
        return list(self._conn.rows)

    def copy(self, sql):
        self._conn.copy_calls.append(sql)
        return FakeCopy(self._conn)


class FakeCopy:
    def __init__(self, conn: "FakeConn") -> None:
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def write_row(self, row):
        self._conn.copied_rows.append(row)


class FakeConn:
    def __init__(self) -> None:
        self.copied_rows: list[tuple] = []
        self.copy_calls: list[str] = []
        self.executed: list[tuple] = []
        self.rows: list[tuple] = []
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1


class FakePool:
    def __init__(self, conn: FakeConn) -> None:
        self._conn = conn

    def connection(self):
        return self._conn

    def close(self):
        pass


class FakeRepo:
    def __init__(self, pool: FakePool) -> None:
        self._pool = pool

    def get_pool(self) -> FakePool:
        return self._pool


def _sample_point(i: int) -> dict:
    return {
        "timestamp": 1700000000.0 + i,
        "uav_id": "UAV-01",
        "lat": 10.77 + i * 0.0001,
        "lon": 106.66 + i * 0.0001,
        "alt": 50.0 + i,
        "speed": 35.0,
        "battery": 90.0,
        "status": "SAFE",
        "distance_km": 0.2,
    }


def test_batch_writer_flushes_by_batch_size_and_interval():
    conn = FakeConn()
    writer = TimescaleBatchWriter(
        FakeRepo(FakePool(conn)),  # type: ignore[arg-type]
        PrometheusMetrics(),
        max_queue_size=100,
        batch_size=5,
        flush_interval=0.1,
    )
    writer.start()
    try:
        for i in range(7):
            assert writer.enqueue(_sample_point(i)) is True
        deadline = time.time() + 2.0
        while len(conn.copied_rows) < 7 and time.time() < deadline:
            time.sleep(0.02)
    finally:
        writer.stop(timeout=2.0)

    assert len(conn.copied_rows) == 7
    assert writer.written_count == 7
    assert writer.dropped_count == 0


def test_batch_writer_drops_when_full_and_drains_on_stop():
    conn = FakeConn()
    writer = TimescaleBatchWriter(
        FakeRepo(FakePool(conn)),  # type: ignore[arg-type]
        PrometheusMetrics(),
        max_queue_size=3,
        batch_size=2,
        flush_interval=0.2,
    )
    assert writer.enqueue(_sample_point(1)) is True
    assert writer.enqueue(_sample_point(2)) is True
    assert writer.enqueue(_sample_point(3)) is True
    assert writer.enqueue(_sample_point(4)) is False
    assert writer.dropped_count == 1

    writer.start()
    writer.stop(timeout=2.0)
    assert len(conn.copied_rows) == 3


def test_repository_query_history_downsampling_sql(monkeypatch):
    conn = FakeConn()
    conn.rows = [(1700000000.0 + i, 10.77, 106.66, 50.0, 35.0, 90.0, "SAFE", 0.2) for i in range(5)]
    monkeypatch.setattr("app.adapters.outbound.timescale_repo.ConnectionPool", lambda **kw: FakePool(conn))
    repo = TimescaleRepository("postgresql://uav:pw@localhost:5432/telemetry")
    pts = repo.query_history("UAV-01", start_ts=1700000000.0, end_ts=1700001000.0, max_points=3)
    assert len(pts) == 5
    assert any("DISTINCT ON (bucket_id)" in sql for sql, _ in conn.executed)


def test_api_archive_history_and_readiness_with_timescaledb_and_fallback(monkeypatch):
    redis_points = [_sample_point(i) for i in range(5)]
    db_points = [_sample_point(i) for i in range(150)]

    class FakeRedisClient:
        def ping(self):
            return True

        def lrange(self, key, start, end):
            return [json.dumps(p) for p in redis_points]

    class FakeStorage:
        def __init__(self):
            self.uploaded = {}

        def health_check(self):
            return True

        def upload_json(self, filename, data):
            self.uploaded[filename] = data
            return filename

    class FakeTSRepo:
        def ping(self):
            return True

        def get_full_trajectory(self, uav_id):
            return list(db_points)

        def query_history(self, uav_id, start_ts=None, end_ts=None, max_points=1000):
            return db_points[:10]

        def close(self):
            pass

    store = RedisStateStore("redis://localhost:6379/0")
    monkeypatch.setattr(RedisStateStore, "client", property(lambda self: FakeRedisClient()))
    storage = FakeStorage()
    ts_repo = FakeTSRepo()
    metrics = PrometheusMetrics()
    cfg = Settings(BACKEND_MODE="api", TIMESCALEDB_ENABLED=True)

    main_module.app.state.container = ApiContainer(
        settings=cfg,
        state_store=store,
        storage=storage,
        publisher=type("Pub", (), {"is_connected": True, "close": lambda s: None})(),  # type: ignore[arg-type]
        metrics=metrics,
        fleet_service=FleetService(store, fleet_ttl_seconds=300, ts_repo=ts_repo, timescaledb_enabled=True),
        archive_service=ArchiveService(store, storage, ts_repo=ts_repo, timescaledb_enabled=True),
        swarm_service=SwarmService(store, None, metrics, fleet_ttl_seconds=300),  # type: ignore[arg-type]
        ts_repo=ts_repo,  # type: ignore[arg-type]
    )
    client = TestClient(main_module.app)

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["timescaledb"] == "connected"

    arch = client.post("/api/logs/archive/UAV-01")
    assert arch.status_code == 200
    assert arch.json()["points_count"] == 150
    assert arch.json()["source"] == "timescaledb"

    hist = client.get("/api/uavs/UAV-01/history?max_points=10")
    assert hist.status_code == 200
    assert hist.json()["source"] == "timescaledb"
    assert hist.json()["points_count"] == 10

    # Fallback when TIMESCALEDB_ENABLED=False
    main_module.app.state.container.fleet_service = FleetService(store, fleet_ttl_seconds=300, timescaledb_enabled=False)
    main_module.app.state.container.archive_service = ArchiveService(store, storage, timescaledb_enabled=False)
    arch_fb = client.post("/api/logs/archive/UAV-01")
    assert arch_fb.status_code == 200
    assert arch_fb.json()["points_count"] == 5
    assert arch_fb.json()["source"] == "redis"


def test_timescale_repo_ensure_schema_idempotent():
    conn = FakeConn()
    repo = TimescaleRepository.__new__(TimescaleRepository)
    repo.database_url = "postgresql://uav:pw@localhost:5432/telemetry"
    repo._pool = FakePool(conn)  # type: ignore[assignment]

    repo.ensure_schema()

    assert conn.commits == 1
    assert len(conn.executed) == 6
    joined_sql = "\n".join(sql for sql, _ in conn.executed)
    assert "CREATE EXTENSION IF NOT EXISTS timescaledb" in joined_sql
    assert "CREATE TABLE IF NOT EXISTS uav_telemetry" in joined_sql
    assert "create_hypertable" in joined_sql
    assert "ADD COLUMN IF NOT EXISTS event_key" in joined_sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uav_event_key_time" in joined_sql
    assert "CREATE INDEX IF NOT EXISTS idx_uav_telemetry_uav_time" in joined_sql
