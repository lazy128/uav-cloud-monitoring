import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = REPO_ROOT / "simulator"
for p in (str(BACKEND_ROOT), str(SIM_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app import main as main_module
from app.adapters.inbound.mqtt.consumer import MQTTConsumer
from app.application.collision_guard import CollisionGuardService as CollisionAvoidanceGuard
from app.domain.models import should_apply_ack
from domain.flight_model import UAVFlightModel


class FakePipeline:
    def __init__(self, store: "FakeCoordinatorRedis") -> None:
        self.store = store
        self.ops: list[tuple] = []

    def zrangebyscore(self, key: str, min_score: float, max_score: str | float) -> "FakePipeline":
        self.ops.append(("zrangebyscore", key, min_score, max_score))
        return self

    def zremrangebyscore(self, key: str, min_score: str | float, max_score: float) -> "FakePipeline":
        self.ops.append(("zremrangebyscore", key, min_score, max_score))
        return self

    def zrange(self, key: str, start: int, end: int) -> "FakePipeline":
        self.ops.append(("zrange", key, start, end))
        return self

    def zscore(self, key: str, member: str) -> "FakePipeline":
        self.ops.append(("zscore", key, member))
        return self

    def hgetall(self, key: str) -> "FakePipeline":
        self.ops.append(("hgetall", key))
        return self

    def hset(self, key: str, mapping: dict) -> "FakePipeline":
        self.ops.append(("hset", key, mapping))
        return self

    def expire(self, key: str, ttl: int) -> "FakePipeline":
        self.ops.append(("expire", key, ttl))
        return self

    def lrange(self, key: str, start: int, end: int) -> "FakePipeline":
        self.ops.append(("lrange", key, start, end))
        return self

    def exists(self, key: str) -> "FakePipeline":
        self.ops.append(("exists", key))
        return self

    def execute(self) -> list:
        out = []
        for op in self.ops:
            cmd = op[0]
            if cmd == "zrangebyscore":
                _, key, min_score, _ = op
                zset = self.store.zsets.get(key, {})
                out.append([m for m, sc in zset.items() if sc >= float(min_score)])
            elif cmd == "zremrangebyscore":
                _, key, _, max_score = op
                zset = self.store.zsets.setdefault(key, {})
                to_del = [m for m, sc in zset.items() if sc <= float(max_score)]
                for m in to_del:
                    del zset[m]
                out.append(len(to_del))
            elif cmd == "zrange":
                _, key, _, _ = op
                zset = self.store.zsets.get(key, {})
                out.append([m for m, _ in sorted(zset.items(), key=lambda kv: kv[1])])
            elif cmd == "zscore":
                _, key, member = op
                out.append(self.store.zsets.get(key, {}).get(member))
            elif cmd == "hgetall":
                _, key = op
                out.append(dict(self.store.hashes.get(key, {})))
            elif cmd == "lrange":
                _, key, _, _ = op
                out.append(list(self.store.lists.get(key, [])))
            elif cmd == "exists":
                _, key = op
                out.append(1 if key in self.store.hashes else 0)
        return out


class FakeCoordinatorRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.lists: dict[str, list[str]] = {}
        self.strings: dict[str, str] = {}
        self.expiries: dict[str, int] = {}

    def ping(self) -> bool:
        return True

    def pipeline(self, transaction: bool = False) -> FakePipeline:
        return FakePipeline(self)

    def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    def hset(self, key: str, mapping: dict[str, str]) -> int:
        target = self.hashes.setdefault(key, {})
        for k, v in mapping.items():
            target[k] = str(v)
        return len(mapping)

    def expire(self, key: str, ttl: int) -> bool:
        self.expiries[key] = ttl
        return True

    def exists(self, key: str) -> int:
        return 1 if key in self.hashes or key in self.strings else 0

    def get(self, key: str) -> str | None:
        return self.strings.get(key)

    def set(self, key: str, value: str, nx: bool = False, px: int | None = None, ex: int | None = None) -> bool:
        if nx and key in self.strings:
            return False
        self.strings[key] = value
        if px is not None:
            self.expiries[key] = px
        if ex is not None:
            self.expiries[key] = ex
        return True

    def pexpire(self, key: str, ttl_ms: int) -> bool:
        if key not in self.strings:
            return False
        self.expiries[key] = ttl_ms
        return True

    def delete(self, key: str) -> int:
        removed = 1 if key in self.strings else 0
        self.strings.pop(key, None)
        return removed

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


class FakePublisher:
    def __init__(self) -> None:
        self.is_connected = True
        self.published: list[tuple[str, dict, int]] = []

    def publish(self, topic: str, payload: str, qos: int = 1, timeout: float = 5.0) -> None:
        self.published.append((topic, json.loads(payload), qos))

    def publish_command(self, topic: str, payload: dict, qos: int = 1) -> None:
        self.published.append((topic, payload, qos))

    def close(self) -> None:
        pass


def test_flight_model_command_state_machine_and_acks():
    model = UAVFlightModel(
        uav_id="UAV-02",
        is_deviant=True,
        orbit_radius_km=0.1,
        altitude_m=60.0,
        speed_kmh=40.0,
        initial_angle_deg=0.0,
    )

    # 1. HOVER stops motion and completes immediately on next step
    ack = model.apply_command({"command_id": "cmd-hover", "command": "HOVER"}, now=100.0)
    assert ack is not None and ack["ack_status"] == "ACCEPTED" and ack["flight_mode"] == "HOVER"
    snap = model.step(dt=1.0, now=101.0)
    assert snap["flight_mode"] == "HOVER"
    assert snap["speed"] == 0.0
    assert snap["is_deviant"] is False
    completed = model.pop_completed_acks()
    assert len(completed) == 1 and completed[0]["ack_status"] == "COMPLETED"

    # 2. SWARM_RTH assigns 10m altitude separation (UAV-02 -> index 1 -> 70m) and lands at < 0.02km
    ack_rth = model.apply_command(
        {"command_id": "cmd-rth", "command": "SWARM_RTH", "assignments": {"UAV-02": {"target_alt": 70.0}}},
        now=102.0,
    )
    assert ack_rth["ack_status"] == "ACCEPTED" and ack_rth["flight_mode"] == "RTH"
    assert model.rth_target_alt_m == 70.0
    for step_idx in range(15):
        snap = model.step(dt=1.0, now=103.0 + step_idx)
    assert snap["distance_from_center_km"] == 0.0
    assert snap["alt"] == 0.0
    assert any(a["ack_status"] == "COMPLETED" for a in model.pop_completed_acks())

    # 3. FORMATION_SYNC converges to target phase_rad, radius_km, and target_alt at execute_at
    model_f = UAVFlightModel(uav_id="UAV-01", orbit_radius_km=0.5, altitude_m=55.0, initial_angle_deg=0.0)
    ack_form = model_f.apply_command(
        {
            "command_id": "cmd-form",
            "command": "FORMATION_SYNC",
            "execute_at": 200.0,
            "assignments": {
                "UAV-01": {
                    "phase_rad": 0.7854,
                    "radius_km": 0.6,
                    "target_alt": 65.0,
                    "angular_speed": 0.08,
                }
            },
        },
        now=200.0,
    )
    assert ack_form["flight_mode"] == "FORMATION"
    for step_idx in range(25):
        snap = model_f.step(dt=1.0, now=201.0 + step_idx)
    assert abs(snap["distance_from_center_km"] - 0.6) < 0.03
    assert abs(snap["alt"] - 65.0) < 2.5
    assert any(a["ack_status"] == "COMPLETED" for a in model_f.pop_completed_acks())

    # 4. AVOID_VECTOR offsets altitude by +15m for duration_sec then restores prior mode and altitude
    model_a = UAVFlightModel(uav_id="UAV-03", altitude_m=70.0)
    ack_avoid = model_a.apply_command(
        {"command_id": "cmd-avoid", "command": "AVOID_VECTOR", "altitude_delta_m": 15.0, "duration_sec": 2.0},
        now=300.0,
    )
    assert ack_avoid["flight_mode"] == "AVOID"
    during = model_a.step(dt=1.0, now=301.0)
    assert during["flight_mode"] == "AVOID"
    assert during["alt"] >= 84.5
    after = model_a.step(dt=1.0, now=302.0)
    assert after["flight_mode"] == "ORBIT"
    assert any(a["ack_status"] == "COMPLETED" for a in model_a.pop_completed_acks())

    # 5. LAND descends altitude to 0 and stops speed, then RESUME lifts off back to ORBIT
    ack_land = model_a.apply_command({"command_id": "cmd-land", "command": "LAND"}, now=303.0)
    assert ack_land["flight_mode"] == "LAND"
    for idx in range(6):
        snap = model_a.step(dt=1.0, now=304.0 + idx)
    assert snap["alt"] == 0.0 and snap["speed"] == 0.0

    ack_resume = model_a.apply_command({"command_id": "cmd-resume", "command": "RESUME"}, now=310.0)
    assert ack_resume["ack_status"] == "ACCEPTED" and ack_resume["flight_mode"] == "ORBIT"
    for idx in range(10):
        snap = model_a.step(dt=1.0, now=311.0 + idx)
    assert snap["flight_mode"] == "ORBIT"
    assert abs(snap["alt"] - 70.0) < 5.0
    assert any(a["ack_status"] == "COMPLETED" for a in model_a.pop_completed_acks())


def test_collision_avoidance_guard_3d_distance_cooldown_and_redis_lock():
    fake_redis = FakeCoordinatorRedis()
    now = time.time()
    fake_redis.zsets["uav:fleet:last_seen"] = {"UAV-01": now - 1.0, "UAV-02": now - 1.0, "UAV-03": now - 1.0}
    # UAV-01 and UAV-02 are ~11m apart horizontally and 5m apart vertically -> conflict!
    fake_redis.hashes["uav:latest:UAV-01"] = {
        "uav_id": "UAV-01",
        "lat": "10.772500",
        "lon": "106.657800",
        "alt": "65.0",
        "flight_mode": "ORBIT",
    }
    fake_redis.hashes["uav:latest:UAV-02"] = {
        "uav_id": "UAV-02",
        "lat": "10.772600",
        "lon": "106.657800",
        "alt": "60.0",
        "flight_mode": "ORBIT",
    }
    # UAV-03 is vertically separated by 25m -> safe, no conflict
    fake_redis.hashes["uav:latest:UAV-03"] = {
        "uav_id": "UAV-03",
        "lat": "10.772550",
        "lon": "106.657800",
        "alt": "90.0",
        "flight_mode": "ORBIT",
    }

    from app.adapters.inbound.metrics.prometheus import PrometheusMetrics
    from app.adapters.outbound.redis_store import RedisStateStore

    store = RedisStateStore("redis://localhost:6379/0")
    store_cls_prop = property(lambda self: fake_redis)
    orig_prop = RedisStateStore.client
    RedisStateStore.client = store_cls_prop  # type: ignore[assignment]
    try:
        pub1 = FakePublisher()
        pub2 = FakePublisher()
        metrics = PrometheusMetrics()
        guard_pod1 = CollisionAvoidanceGuard(
            state_store=store,
            publisher=pub1,
            metrics=metrics,
            pod_id="worker-pod-1",
        )
        guard_pod2 = CollisionAvoidanceGuard(
            state_store=store,
            publisher=pub2,
            metrics=metrics,
            pod_id="worker-pod-2",
        )
        # Distributed lock: only pod1 acquires
        assert store.acquire_lock(guard_pod1.LOCK_KEY, "worker-pod-1", 1500) is True
        assert store.acquire_lock(guard_pod2.LOCK_KEY, "worker-pod-2", 1500) is False
        assert len(guard_pod1.scan_once(now=now)) == 1
        assert guard_pod1.scan_once(now=now + 1.0) == []
    finally:
        RedisStateStore.client = orig_prop  # type: ignore[assignment]


def test_swarm_commands_endpoint_and_status_ack_flow(monkeypatch):
    fake_redis = FakeCoordinatorRedis()
    now = time.time()
    fake_redis.zsets["uav:fleet:last_seen"] = {"UAV-01": now - 1.0, "UAV-02": now - 1.0}
    for idx, uid in enumerate(("UAV-01", "UAV-02")):
        fake_redis.hashes[f"uav:latest:{uid}"] = {
            "uav_id": uid,
            "lat": "10.7725",
            "lon": "106.6578",
            "alt": str(50.0 + idx * 10.0),
            "speed": "40.0",
            "battery": "95.0",
            "timestamp": str(now - 1.0),
            "distance_km": "0.3",
            "status": "NORMAL",
            "flight_mode": "ORBIT",
        }

    from app.adapters.inbound.metrics.prometheus import PrometheusMetrics
    from app.adapters.outbound.redis_store import RedisStateStore
    from app.application.archive_service import ArchiveService
    from app.application.fleet_service import FleetService
    from app.application.swarm_service import SwarmService
    from app.bootstrap import ApiContainer
    from app.config.settings import Settings

    store = RedisStateStore("redis://localhost:6379/0")
    monkeypatch.setattr(RedisStateStore, "client", property(lambda self: fake_redis))
    pub = FakePublisher()
    metrics = PrometheusMetrics()
    cfg = Settings(BACKEND_MODE="api", TIMESCALEDB_ENABLED=False)
    main_module.app.state.container = ApiContainer(
        settings=cfg,
        state_store=store,
        storage=type("S", (), {"health_check": lambda s: True})(),  # type: ignore[arg-type]
        publisher=pub,
        metrics=metrics,
        fleet_service=FleetService(store, fleet_ttl_seconds=300),
        archive_service=ArchiveService(store, None),  # type: ignore[arg-type]
        swarm_service=SwarmService(store, pub, metrics, fleet_ttl_seconds=300),
    )

    client = TestClient(main_module.app)

    # 1. SWARM_RTH broadcast with 10m altitude separation
    resp = client.post("/api/swarm/commands", json={"command": "SWARM_RTH", "base_alt": 50.0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["command"] == "SWARM_RTH"
    assert body["assignments"]["UAV-01"]["target_alt"] == 50.0
    assert body["assignments"]["UAV-02"]["target_alt"] == 60.0
    assert pub.published[-1][0] == "swarm/all/commands"
    assert pub.published[-1][2] == 1

    # 2. FORMATION_SYNC Circle broadcast
    resp_form = client.post(
        "/api/swarm/commands",
        json={"command": "FORMATION_SYNC", "formation": "CIRCLE", "radius_km": 0.6, "base_alt": 70.0},
    )
    assert resp_form.status_code == 200
    form_body = resp_form.json()
    assert form_body["assignments"]["UAV-01"]["phase_rad"] == 0.0
    assert form_body["assignments"]["UAV-01"]["target_alt"] == 70.0

    # 3. Direct Backend -> Simulator contract check for FORMATION_SYNC (CIRCLE & V_SHAPE)
    for formation_name in ("CIRCLE", "V_SHAPE"):
        resp_f = client.post(
            "/api/swarm/commands",
            json={"command": "FORMATION_SYNC", "formation": formation_name, "radius_km": 0.5, "base_alt": 60.0},
        )
        assert resp_f.status_code == 200
        payload = pub.published[-1][1]
        for uid in ("UAV-01", "UAV-02"):
            m = UAVFlightModel(uav_id=uid, orbit_radius_km=0.3, altitude_m=80.0)
            ack = m.apply_command(payload, now=payload["execute_at"])
            assert ack is not None and ack["ack_status"] == "ACCEPTED"
            for s in range(15):
                snap = m.step(dt=1.0, now=payload["execute_at"] + s + 1)
            expected_r = payload["assignments"][uid]["radius_km"]
            expected_alt = payload["assignments"][uid]["target_alt"]
            assert abs(snap["distance_from_center_km"] - expected_r) < 0.03
            assert abs(snap["alt"] - expected_alt) < 2.0
