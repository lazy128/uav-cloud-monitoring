"""Application service for processing inbound telemetry and command ACKs."""
from __future__ import annotations

import logging
import time
from typing import Any

from ..domain.geofence import check_corridor
from ..domain.models import should_apply_ack
from ..ports.metrics import MetricsRecorderPort
from ..ports.state_store import StateStorePort
from ..ports.timeseries import TimeSeriesWriterPort

logger = logging.getLogger("uav.telemetry_service")


class TelemetryService:
    """Processes UAV telemetry and status ACK messages."""

    def __init__(
        self,
        state_store: StateStorePort,
        metrics: MetricsRecorderPort,
        *,
        safety_center_lat: float,
        safety_center_lon: float,
        safety_radius_km: float,
        latest_ttl_seconds: int,
        fleet_ttl_seconds: int,
        ts_writer: TimeSeriesWriterPort | None = None,
    ) -> None:
        self._store = state_store
        self._metrics = metrics
        self._center_lat = safety_center_lat
        self._center_lon = safety_center_lon
        self._radius_km = safety_radius_km
        self._latest_ttl = latest_ttl_seconds
        self._fleet_ttl = fleet_ttl_seconds
        self._ts_writer = ts_writer

    def handle_telemetry(self, data: dict[str, Any]) -> None:
        uav_id = data["uav_id"]
        lat = float(data["lat"])
        lon = float(data["lon"])
        alt = float(data["alt"])
        speed = float(data.get("speed", 0.0))
        battery = float(data.get("battery", 100.0))
        ts = float(data.get("timestamp", time.time()))
        flight_mode = str(data.get("flight_mode", "ORBIT"))

        self._metrics.inc_telemetry_received(uav_id)
        status, distance_km = check_corridor(
            lat, lon, self._center_lat, self._center_lon, self._radius_km
        )
        if status == "WARNING_OFF_TRACK":
            self._metrics.inc_geofence_warning(uav_id)

        latest_mapping = {
            "uav_id": uav_id,
            "lat": lat,
            "lon": lon,
            "alt": alt,
            "speed": speed,
            "battery": battery,
            "status": status,
            "distance_km": distance_km,
            "flight_mode": flight_mode,
            "timestamp": ts,
        }
        point = {"lat": lat, "lon": lon, "alt": alt, "timestamp": ts, "status": status}
        self._store.save_telemetry_hot(
            uav_id=uav_id,
            latest_mapping=latest_mapping,
            point=point,
            timestamp=ts,
            latest_ttl_seconds=self._latest_ttl,
            fleet_ttl_seconds=self._fleet_ttl,
        )

        if self._ts_writer is not None:
            ok = self._ts_writer.enqueue(
                {
                    "timestamp": ts,
                    "uav_id": uav_id,
                    "lat": lat,
                    "lon": lon,
                    "alt": alt,
                    "speed": speed,
                    "battery": battery,
                    "status": status,
                    "distance_km": distance_km,
                }
            )
            if not ok:
                self._metrics.inc_telemetry_dropped("queue_full")
            self._metrics.set_queue_size(self._ts_writer.queue_size)

    def handle_status_ack(self, data: dict[str, Any], topic_uav_id: str | None = None) -> None:
        uav_id = data.get("uav_id") or topic_uav_id
        if not uav_id:
            return
        command_id = data.get("command_id")
        ack_status = str(data.get("ack_status", "ACCEPTED"))
        flight_mode = str(data.get("flight_mode", "ORBIT"))
        ts = float(data.get("timestamp", time.time()))

        existing = self._store.get_command_state(uav_id)
        if not should_apply_ack(
            existing.get("command_id"),
            existing.get("ack_status"),
            command_id,
            ack_status,
        ):
            return

        self._store.save_command_ack(
            uav_id=uav_id,
            command_id=command_id,
            ack_status=ack_status,
            flight_mode=flight_mode,
            timestamp=ts,
        )
        logger.debug("ACK recorded for %s cmd=%s status=%s mode=%s", uav_id, command_id, ack_status, flight_mode)
