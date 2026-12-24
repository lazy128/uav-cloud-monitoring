"""Redis outbound adapter implementing StateStorePort."""
from __future__ import annotations

import json
import time
from typing import Any

import redis


class RedisStateStore:
    """Thread-safe Redis adapter for UAV hot state, paths, ACKs, and locks."""

    FLEET_KEY = "uav:fleet:last_seen"

    def __init__(self, redis_url: str, max_connections: int = 32) -> None:
        self._pool = redis.ConnectionPool.from_url(
            redis_url,
            decode_responses=True,
            max_connections=max_connections,
            socket_connect_timeout=3,
            socket_timeout=3,
        )

    @property
    def client(self) -> redis.Redis:
        return redis.Redis(connection_pool=self._pool)

    def get_active_uav_ids(self, fleet_ttl_seconds: int) -> list[str]:
        cutoff = time.time() - fleet_ttl_seconds
        r = self.client
        r.zremrangebyscore(self.FLEET_KEY, "-inf", cutoff)
        return sorted(r.zrangebyscore(self.FLEET_KEY, cutoff, "+inf"))

    def is_uav_active(self, uav_id: str, fleet_ttl_seconds: int) -> bool:
        score = self.client.zscore(self.FLEET_KEY, uav_id)
        return score is not None and score >= (time.time() - fleet_ttl_seconds)

    def get_latest_states(self, uav_ids: list[str]) -> dict[str, dict[str, str]]:
        if not uav_ids:
            return {}
        pipe = self.client.pipeline()
        for uid in uav_ids:
            pipe.hgetall(f"uav:latest:{uid}")
        results = pipe.execute()
        return {uid: res for uid, res in zip(uav_ids, results) if res}

    def get_latest_state(self, uav_id: str) -> dict[str, str]:
        return self.client.hgetall(f"uav:latest:{uav_id}")

    def get_paths(self, uav_ids: list[str], limit: int = 100) -> dict[str, list[dict[str, Any]]]:
        if not uav_ids:
            return {}
        pipe = self.client.pipeline()
        for uid in uav_ids:
            pipe.lrange(f"uav:path:{uid}", -limit, -1)
        results = pipe.execute()
        return {
            uid: [json.loads(p) for p in raw_list]
            for uid, raw_list in zip(uav_ids, results)
        }

    def get_path(self, uav_id: str, limit: int = 100) -> list[dict[str, Any]]:
        raw_list = self.client.lrange(f"uav:path:{uav_id}", -limit, -1)
        return [json.loads(p) for p in raw_list]

    def get_command_states(self, uav_ids: list[str]) -> dict[str, dict[str, str]]:
        if not uav_ids:
            return {}
        pipe = self.client.pipeline()
        for uid in uav_ids:
            pipe.hgetall(f"uav:command:{uid}")
        results = pipe.execute()
        return {uid: res for uid, res in zip(uav_ids, results) if res}

    def get_command_state(self, uav_id: str) -> dict[str, str]:
        return self.client.hgetall(f"uav:command:{uav_id}")

    def save_telemetry_hot(
        self,
        uav_id: str,
        latest_mapping: dict[str, Any],
        point: dict[str, Any],
        timestamp: float,
        latest_ttl_seconds: int,
        fleet_ttl_seconds: int,
        path_maxlen: int = 100,
    ) -> None:
        pipe = self.client.pipeline()
        pipe.hset(f"uav:latest:{uav_id}", mapping=latest_mapping)
        pipe.expire(f"uav:latest:{uav_id}", latest_ttl_seconds)
        pipe.rpush(f"uav:path:{uav_id}", json.dumps(point))
        pipe.ltrim(f"uav:path:{uav_id}", -path_maxlen, -1)
        pipe.expire(f"uav:path:{uav_id}", latest_ttl_seconds)
        pipe.zadd(self.FLEET_KEY, {uav_id: timestamp})
        pipe.zremrangebyscore(self.FLEET_KEY, "-inf", timestamp - fleet_ttl_seconds)
        pipe.execute()

    def save_command_ack(
        self,
        uav_id: str,
        command_id: str | None,
        ack_status: str,
        flight_mode: str,
        timestamp: float,
        ttl_seconds: int = 3600,
    ) -> None:
        pipe = self.client.pipeline()
        pipe.hset(
            f"uav:command:{uav_id}",
            mapping={
                "command_id": command_id or "",
                "ack_status": ack_status,
                "flight_mode": flight_mode,
                "updated_at": timestamp,
            },
        )
        pipe.expire(f"uav:command:{uav_id}", ttl_seconds)
        pipe.hset(f"uav:latest:{uav_id}", mapping={"flight_mode": flight_mode})
        pipe.execute()

    def save_command_sent(
        self,
        uav_id: str,
        command_id: str,
        command: str,
        timestamp: float,
        ttl_seconds: int = 3600,
    ) -> None:
        pipe = self.client.pipeline()
        pipe.hset(
            f"uav:command:{uav_id}",
            mapping={
                "command_id": command_id,
                "command": command,
                "ack_status": "SENT",
                "updated_at": timestamp,
            },
        )
        pipe.expire(f"uav:command:{uav_id}", ttl_seconds)
        pipe.execute()

    def acquire_lock(self, key: str, owner_id: str, ttl_ms: int) -> bool:
        return bool(self.client.set(key, owner_id, nx=True, px=ttl_ms))

    def ping(self) -> bool:
        return bool(self.client.ping())

    def close(self) -> None:
        self._pool.disconnect()
