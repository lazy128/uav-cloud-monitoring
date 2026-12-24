import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as main_module
from app.adapters.outbound.s3_storage import S3Storage
from app.config.settings import Settings


class FakePipeline:
    def __init__(self, redis_store: "FakeRedis") -> None:
        self.store = redis_store
        self.ops: list[tuple] = []

    def zremrangebyscore(self, key: str, min_score: str | float, max_score: float) -> "FakePipeline":
        self.ops.append(("zremrangebyscore", key, min_score, max_score))
        return self

    def zrange(self, key: str, start: int, end: int) -> "FakePipeline":
        self.ops.append(("zrange", key, start, end))
        return self

    def hgetall(self, key: str) -> "FakePipeline":
        self.ops.append(("hgetall", key))
        return self

    def lrange(self, key: str, start: int, end: int) -> "FakePipeline":
        self.ops.append(("lrange", key, start, end))
        return self

    def zscore(self, key: str, member: str) -> "FakePipeline":
        self.ops.append(("zscore", key, member))
        return self

    def exists(self, key: str) -> "FakePipeline":
        self.ops.append(("exists", key))
        return self

    def hset(self, key: str, mapping: dict) -> "FakePipeline":
        self.ops.append(("hset", key, mapping))
        return self

    def expire(self, key: str, ttl: int) -> "FakePipeline":
        self.ops.append(("expire", key, ttl))
        return self

    def execute(self) -> list:
        results = []
        for op in self.ops:
            cmd = op[0]
            if cmd == "zremrangebyscore":
                _, key, _, max_score = op
                zset = self.store.zsets.setdefault(key, {})
                to_del = [m for m, score in zset.items() if score <= float(max_score)]
                for m in to_del:
                    del zset[m]
                results.append(len(to_del))
            elif cmd == "zrange":
                _, key, _, _ = op
                zset = self.store.zsets.get(key, {})
                results.append([m for m, _ in sorted(zset.items(), key=lambda kv: kv[1])])
            elif cmd == "hgetall":
                _, key = op
                results.append(dict(self.store.hashes.get(key, {})))
            elif cmd == "lrange":
                _, key, _, _ = op
                results.append(list(self.store.lists.get(key, [])))
            elif cmd == "zscore":
                _, key, member = op
                results.append(self.store.zsets.get(key, {}).get(member))
            elif cmd == "exists":
                _, key = op
                results.append(1 if key in self.store.hashes else 0)
            elif cmd == "hset":
                _, key, mapping = op
                self.store.hset(key, mapping=mapping)
                results.append(1)
            elif cmd == "expire":
                _, key, ttl = op
                results.append(self.store.expire(key, ttl))
        return results


class FakeRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.lists: dict[str, list[str]] = {}
        self.expiries: dict[str, int] = {}

    def ping(self) -> bool:
        return True

    def zremrangebyscore(self, key: str, min_score: str | float, max_score: float) -> int:
        z = self.zsets.get(key, {})
        to_del = [m for m, s in z.items() if s <= float(max_score)]
        for m in to_del:
            del z[m]
        return len(to_del)

    def zrangebyscore(self, key: str, min_score: str | float, max_score: str | float) -> list[str]:
        z = self.zsets.get(key, {})
        lo = float("-inf") if min_score == "-inf" else float(min_score)
        hi = float("inf") if max_score == "+inf" else float(max_score)
        return [m for m, s in z.items() if lo <= s <= hi]

    def zscore(self, key: str, member: str) -> float | None:
        return self.zsets.get(key, {}).get(member)

    def pipeline(self, transaction: bool = False) -> FakePipeline:
        return FakePipeline(self)

    def hset(self, key: str, mapping: dict[str, str]) -> int:
        self.hashes[key] = {k: str(v) for k, v in mapping.items()}
        return len(mapping)

    def expire(self, key: str, ttl: int) -> bool:
        self.expiries[key] = ttl
        return True

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        return list(self.lists.get(key, []))


class FakeBody:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.closed = False

    def read(self) -> bytes:
        return self.data

    def close(self) -> None:
        self.closed = True


class FakePaginator:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    def paginate(self, Bucket: str):  # noqa: N803
        now = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
        contents = [
            {"Key": key, "Size": len(val), "LastModified": now}
            for key, val in self.objects.items()
        ]
        yield {"Contents": contents}


class FakeBotoS3Client:
    def __init__(self) -> None:
        self.head_called = 0
        self.create_called = 0
        self.objects: dict[str, bytes] = {}

    def head_bucket(self, Bucket: str):  # noqa: N803
        self.head_called += 1
        raise ClientError(
            {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
            "HeadBucket",
        )

    def create_bucket(self, **kwargs):
        self.create_called += 1

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str):  # noqa: N803
        self.objects[Key] = Body

    def get_paginator(self, name: str):
        assert name == "list_objects_v2"
        return FakePaginator(self.objects)

    def get_object(self, Bucket: str, Key: str):  # noqa: N803
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject",
            )
        return {"Body": FakeBody(self.objects[Key])}


def test_settings_resolution_k3s_vs_aws(monkeypatch):
    monkeypatch.delenv("S3_AUTO_CREATE_BUCKET", raising=False)
    k3s = Settings(
        REDIS_HOST="redis",
        REDIS_PORT=6379,
        MINIO_ENDPOINT="minio:9000",
        MINIO_ACCESS_KEY="demo-root-password-change-me",
        MINIO_SECRET_KEY="demo-root-password-change-me",
    )
    assert k3s.effective_redis_url == "redis://redis:6379/0"
    assert k3s.effective_s3_endpoint_url == "http://minio:9000"
    assert k3s.effective_s3_auto_create_bucket is True

    aws = Settings(
        REDIS_URL="rediss://:tok@cache.example.com:6379/0",
        S3_ENDPOINT_URL="",
        S3_BUCKET="prod-bucket",
        S3_REGION="ap-southeast-1",
        S3_ACCESS_KEY="",
        S3_SECRET_KEY="",
        S3_AUTO_CREATE_BUCKET=False,
    )
    assert aws.effective_redis_url == "rediss://:tok@cache.example.com:6379/0"
    assert aws.effective_s3_endpoint_url is None
    assert aws.effective_s3_access_key is None
    assert aws.effective_s3_secret_key is None
    assert aws.effective_s3_bucket == "prod-bucket"
    assert aws.effective_s3_auto_create_bucket is False

    # Kubernetes service-link env vars (e.g. BACKEND_PORT=tcp://10.43.0.1:8000) must not crash Settings
    k8s_svc = Settings(
        BACKEND_PORT="tcp://10.43.101.188:8000",
        REDIS_PORT="tcp://10.43.139.111:6379",
    )
    assert k8s_svc.BACKEND_PORT == 8000
    assert k8s_svc.REDIS_PORT == 6379


def test_s3_storage_iam_mode_and_operations(monkeypatch):
    fake_client = FakeBotoS3Client()
    storage = S3Storage()
    storage.client = fake_client

    monkeypatch.setenv("S3_AUTO_CREATE_BUCKET", "false")
    monkeypatch.setattr("app.adapters.outbound.s3_storage.settings.S3_AUTO_CREATE_BUCKET", False)
    key = storage.save_flight_log("UAV-01", [{"lat": 10.77, "lon": 106.65}])
    assert key.startswith("UAV-01_") and key.endswith(".json")
    assert fake_client.head_called == 0
    assert fake_client.create_called == 0

    logs = storage.list_flight_logs()
    assert len(logs) == 1 and logs[0]["filename"] == key

    data = storage.get_flight_log(key)
    assert data["uav_id"] == "UAV-01"

    try:
        storage.get_flight_log("missing.json")
        raise AssertionError("Expected FileNotFoundError")
    except FileNotFoundError:
        pass

    try:
        storage.get_flight_log("../secret.json")
        raise AssertionError("Expected FileNotFoundError for path traversal")
    except FileNotFoundError:
        pass


def test_api_uavs_batched_paths_ghost_cleanup_health_and_commands(monkeypatch):
    fake_redis = FakeRedis()
    now = time.time()
    # Active UAV-01 and expired ghost STRESS-001
    fake_redis.zsets["uav:fleet:last_seen"] = {
        "UAV-01": now - 5,
        "STRESS-001": now - 600,
    }
    fake_redis.hashes["uav:latest:UAV-01"] = {
        "uav_id": "UAV-01",
        "lat": "10.7725",
        "lon": "106.6578",
        "alt": "60.0",
        "speed": "40.0",
        "battery": "95.0",
        "timestamp": str(now - 5),
        "distance_km": "0.1",
        "status": "NORMAL",
    }
    fake_redis.lists["uav:path:UAV-01"] = [
        json.dumps({"lat": 10.772, "lon": 106.657, "timestamp": now - 10}),
        json.dumps({"lat": 10.7725, "lon": 106.6578, "timestamp": now - 5}),
    ]

    published: list[tuple[str, str, int]] = []

    class FakePublisher:
        is_connected = True

        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

        def publish_command(self, topic: str, payload: dict, qos: int = 1) -> None:
            published.append((topic, json.dumps(payload), qos))

        def close(self) -> None:
            pass

    class FakeStorage:
        def health_check(self) -> bool:
            return True

    from app.adapters.inbound.metrics.prometheus import PrometheusMetrics
    from app.adapters.outbound.redis_store import RedisStateStore
    from app.application.archive_service import ArchiveService
    from app.application.fleet_service import FleetService
    from app.application.swarm_service import SwarmService
    from app.bootstrap import ApiContainer

    store = RedisStateStore("redis://localhost:6379/0")
    monkeypatch.setattr(RedisStateStore, "client", property(lambda self: fake_redis))
    pub = FakePublisher()
    metrics = PrometheusMetrics()
    storage = FakeStorage()
    cfg = Settings(BACKEND_MODE="api", TIMESCALEDB_ENABLED=False)
    main_module.app.state.container = ApiContainer(
        settings=cfg,
        state_store=store,
        storage=storage,
        publisher=pub,
        metrics=metrics,
        fleet_service=FleetService(store, fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS),
        archive_service=ArchiveService(store, storage),
        swarm_service=SwarmService(store, pub, metrics, fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS),
    )

    client = TestClient(main_module.app)

    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["mode"] == "api"

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"redis": True, "mqtt_publisher": True}

    fleet = client.get("/api/uavs")
    assert fleet.status_code == 200
    assert fleet.json()["total"] == 1
    assert "paths" not in fleet.json()
    assert "STRESS-001" not in fake_redis.zsets["uav:fleet:last_seen"]

    batched = client.get("/api/uavs?include_paths=true")
    assert batched.status_code == 200
    body = batched.json()
    assert body["total"] == 1
    assert len(body["paths"]["UAV-01"]) == 2

    cmd = client.post("/api/uavs/UAV-01/command", json={"command": "RTH"})
    assert cmd.status_code == 200
    assert cmd.json()["status"] == "command_sent"
    assert cmd.json()["uav_id"] == "UAV-01"
    assert cmd.json()["command"] == "RTH"
    assert len(published) == 1
    assert published[0][0] == "uav/UAV-01/commands"
    assert published[0][2] == 1
    assert fake_redis.expiries["uav:command:UAV-01"] == 3600
