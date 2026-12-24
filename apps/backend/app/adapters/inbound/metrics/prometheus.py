"""Prometheus outbound/inbound metrics adapter implementing MetricsRecorderPort."""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

TELEMETRY_MESSAGES_TOTAL = Counter(
    "uav_telemetry_messages_total",
    "Total MQTT telemetry messages received by the backend worker",
    ["uav_id"],
)

TELEMETRY_DROPPED_TOTAL = Counter(
    "uav_telemetry_dropped_total",
    "Total telemetry messages dropped or failed before persistence",
    ["reason"],
)

TIMESCALE_BATCH_WRITE_SECONDS = Histogram(
    "timescaledb_batch_write_seconds",
    "Latency of TimescaleDB COPY batch writes in seconds",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

TIMESCALE_QUEUE_SIZE = Gauge(
    "timescaledb_queue_size",
    "Current number of telemetry records buffered in the TimescaleBatchWriter queue",
)

TELEMETRY_WRITTEN_TOTAL = Counter(
    "uav_telemetry_written_total",
    "Total telemetry rows successfully flushed to TimescaleDB",
)

TELEMETRY_FLUSH_ERRORS_TOTAL = Counter(
    "uav_telemetry_flush_errors_total",
    "Total TimescaleDB batch flush errors",
)

GEOFENCE_WARNINGS_TOTAL = Counter(
    "uav_geofence_warnings_total",
    "Total geofence corridor breach warnings detected",
    ["uav_id"],
)

COLLISION_AVOIDANCE_TOTAL = Counter(
    "uav_collision_avoidance_total",
    "Total 3D collision avoidance command pairs dispatched by SwarmCoordinator",
)

COMMANDS_PUBLISHED_TOTAL = Counter(
    "uav_commands_published_total",
    "Total UAV or swarm commands published via MQTT",
    ["scope", "command"],
)


class PrometheusMetrics:
    """Prometheus-backed implementation of MetricsRecorderPort."""

    def inc_telemetry_received(self, uav_id: str) -> None:
        TELEMETRY_MESSAGES_TOTAL.labels(uav_id=uav_id).inc()

    def inc_telemetry_dropped(self, reason: str) -> None:
        TELEMETRY_DROPPED_TOTAL.labels(reason=reason).inc()

    def inc_geofence_warning(self, uav_id: str) -> None:
        GEOFENCE_WARNINGS_TOTAL.labels(uav_id=uav_id).inc()

    def inc_collision_avoidance(self) -> None:
        COLLISION_AVOIDANCE_TOTAL.inc()

    def inc_command_published(self, scope: str, command: str) -> None:
        COMMANDS_PUBLISHED_TOTAL.labels(scope=scope, command=command).inc()

    def observe_batch_write(self, duration_seconds: float, written_count: int) -> None:
        TIMESCALE_BATCH_WRITE_SECONDS.observe(duration_seconds)
        TELEMETRY_WRITTEN_TOTAL.inc(written_count)

    def inc_batch_flush_error(self) -> None:
        TELEMETRY_FLUSH_ERRORS_TOTAL.inc()

    def set_queue_size(self, size: int) -> None:
        TIMESCALE_QUEUE_SIZE.set(size)
