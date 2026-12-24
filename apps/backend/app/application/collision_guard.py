"""Distributed-lock protected 3D collision avoidance coordinator service."""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid

from ..domain.collision import detect_collision_pairs
from ..ports.broker import CommandPublisherPort
from ..ports.metrics import MetricsRecorderPort
from ..ports.state_store import StateStorePort

logger = logging.getLogger("uav.collision_guard")


class CollisionGuardService:
    """Scans active UAV 3D positions every 0.5s and dispatches AVOID_VECTOR pairs."""

    LOCK_KEY = "uav:coordinator:lock"
    LOCK_TTL_MS = 1500
    SCAN_INTERVAL_SEC = 0.5

    def __init__(
        self,
        state_store: StateStorePort,
        publisher: CommandPublisherPort,
        metrics: MetricsRecorderPort,
        *,
        fleet_ttl_seconds: int = 300,
        horiz_threshold_m: float = 50.0,
        vert_threshold_m: float = 15.0,
        avoid_delta_m: float = 15.0,
        avoid_duration_sec: float = 8.0,
        cooldown_sec: float = 10.0,
        pod_id: str | None = None,
    ) -> None:
        self._store = state_store
        self._publisher = publisher
        self._metrics = metrics
        self._fleet_ttl = fleet_ttl_seconds
        self._horiz_m = horiz_threshold_m
        self._vert_m = vert_threshold_m
        self._avoid_delta_m = avoid_delta_m
        self._avoid_duration_sec = avoid_duration_sec
        self._cooldown_sec = cooldown_sec
        self._pod_id = pod_id or f"{os.getenv('HOSTNAME', 'worker')}-{uuid.uuid4().hex[:6]}"
        self._cooldowns: dict[tuple[str, str], float] = {}
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="collision-guard", daemon=True)
        self._thread.start()
        logger.info("CollisionGuard started (pod_id=%s)", self._pod_id)

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        logger.info("CollisionGuard stopped (pod_id=%s)", self._pod_id)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._store.acquire_lock(self.LOCK_KEY, self._pod_id, self.LOCK_TTL_MS):
                    self.scan_once()
            except Exception as exc:
                logger.warning("CollisionGuard scan error: %s", exc)
            self._stop_event.wait(self.SCAN_INTERVAL_SEC)

    def scan_once(self, now: float | None = None) -> list[tuple[str, str]]:
        ts = now if now is not None else time.time()
        uav_ids = self._store.get_active_uav_ids(self._fleet_ttl)
        if len(uav_ids) < 2:
            return []

        raw_states = self._store.get_latest_states(uav_ids)
        uav_states: list[dict] = []
        for uid in uav_ids:
            raw = raw_states.get(uid)
            if not raw:
                continue
            try:
                uav_states.append(
                    {
                        "uav_id": uid,
                        "lat": float(raw["lat"]),
                        "lon": float(raw["lon"]),
                        "alt": float(raw["alt"]),
                        "flight_mode": str(raw.get("flight_mode", "ORBIT")),
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue

        candidates = detect_collision_pairs(
            uav_states,
            horiz_threshold_m=self._horiz_m,
            vert_threshold_m=self._vert_m,
            avoid_delta_m=self._avoid_delta_m,
            avoid_duration_sec=self._avoid_duration_sec,
            now=ts,
        )

        triggered: list[tuple[str, str]] = []
        for pair in candidates:
            key = (min(pair.uav_a, pair.uav_b), max(pair.uav_a, pair.uav_b))
            if ts - self._cooldowns.get(key, 0.0) < self._cooldown_sec:
                continue
            self._publisher.publish_command(f"uav/{pair.uav_a}/commands", pair.cmd_a, qos=1)
            self._publisher.publish_command(f"uav/{pair.uav_b}/commands", pair.cmd_b, qos=1)
            self._cooldowns[key] = ts
            self._metrics.inc_collision_avoidance()
            triggered.append(key)
            logger.warning(
                "Collision avoidance triggered for %s <-> %s (horiz=%.1fm, vert=%.1fm)",
                pair.uav_a,
                pair.uav_b,
                pair.horiz_m,
                pair.vert_m,
            )
        return triggered
