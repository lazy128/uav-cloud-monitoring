"""Application service for single-UAV and swarm-wide command dispatch."""
from __future__ import annotations

import time
import uuid
from typing import Any

from ..domain.swarm import build_swarm_assignments
from ..ports.broker import CommandPublisherPort
from ..ports.metrics import MetricsRecorderPort
from ..ports.state_store import StateStorePort


class SwarmService:
    """Publishes single-UAV and swarm-wide commands and records SENT state."""

    def __init__(
        self,
        state_store: StateStorePort,
        publisher: CommandPublisherPort,
        metrics: MetricsRecorderPort,
        *,
        fleet_ttl_seconds: int,
    ) -> None:
        self._store = state_store
        self._publisher = publisher
        self._metrics = metrics
        self._fleet_ttl = fleet_ttl_seconds

    def send_single_command(
        self, uav_id: str, command: str, reason: str = ""
    ) -> dict[str, Any]:
        if not self._store.is_uav_active(uav_id, self._fleet_ttl):
            raise LookupError(f"UAV {uav_id} not found")

        command_id = f"cmd-{uuid.uuid4().hex[:8]}"
        now = time.time()
        payload = {
            "command": command,
            "command_id": command_id,
            "uav_id": uav_id,
            "reason": reason,
            "timestamp": now,
        }
        self._publisher.publish_command(f"uav/{uav_id}/commands", payload, qos=1)
        self._metrics.inc_command_published("single", command)
        self._store.save_command_sent(uav_id, command_id, command, now)
        return {
            "status": "command_sent",
            "command_id": command_id,
            "uav_id": uav_id,
            "command": command,
        }

    def send_swarm_command(
        self,
        *,
        command: str,
        formation: str = "CIRCLE",
        radius_km: float = 0.5,
        angular_speed: float = 0.08,
        base_alt: float = 60.0,
        lead_time_sec: float = 2.0,
    ) -> dict[str, Any]:
        uav_ids = self._store.get_active_uav_ids(self._fleet_ttl)
        if not uav_ids:
            raise LookupError("No active UAVs in fleet")

        command_id = f"swarm-{uuid.uuid4().hex[:8]}"
        now = time.time()
        execute_at = round(now + max(0.2, lead_time_sec), 3)
        assignments = build_swarm_assignments(
            command=command,
            uav_ids=uav_ids,
            formation=formation,
            radius_km=radius_km,
            angular_speed=angular_speed,
            base_alt=base_alt,
        )
        payload = {
            "command": command,
            "command_id": command_id,
            "formation": formation,
            "execute_at": execute_at,
            "assignments": assignments,
            "timestamp": now,
        }
        self._publisher.publish_command("swarm/all/commands", payload, qos=1)
        self._metrics.inc_command_published("swarm", command)
        for uid in assignments:
            self._store.save_command_sent(uid, command_id, command, now)
        return {
            "status": "swarm_command_sent",
            "command_id": command_id,
            "command": command,
            "formation": formation,
            "execute_at": execute_at,
            "uav_count": len(assignments),
            "assignments": assignments,
        }
