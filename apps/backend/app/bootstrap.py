"""Composition Root wiring outbound/inbound adapters to application services."""
from __future__ import annotations

from dataclasses import dataclass
import logging

from .adapters.inbound.metrics.prometheus import PrometheusMetrics
from .adapters.inbound.mqtt.consumer import MQTTConsumer
from .adapters.outbound.mqtt_publisher import MQTTPublisher
from .adapters.outbound.redis_store import RedisStateStore
from .adapters.outbound.s3_storage import S3Storage
from .adapters.outbound.timescale_repo import TimescaleRepository
from .adapters.outbound.timescale_writer import TimescaleBatchWriter
from .adapters.outbound.stream_writer import StreamWriter
from .application.archive_service import ArchiveService
from .application.collision_guard import CollisionGuardService
from .application.fleet_service import FleetService
from .application.swarm_service import SwarmService
from .application.telemetry_service import TelemetryService
from .config.settings import Settings, settings

logger = logging.getLogger("uav.bootstrap")


@dataclass
class ApiContainer:
    settings: Settings
    state_store: RedisStateStore
    storage: S3Storage
    publisher: MQTTPublisher
    metrics: PrometheusMetrics
    fleet_service: FleetService
    archive_service: ArchiveService
    swarm_service: SwarmService
    ts_repo: TimescaleRepository | None = None
    ts_writer: TimescaleBatchWriter | None = None
    mqtt_consumer: MQTTConsumer | None = None
    collision_guard: CollisionGuardService | None = None

    def start(self) -> None:
        self.publisher.start()
        if self.ts_writer is not None:
            self.ts_writer.start()
        if self.mqtt_consumer is not None:
            self.mqtt_consumer.start()
        if self.collision_guard is not None:
            self.collision_guard.start()

    def stop(self) -> None:
        if self.collision_guard is not None:
            self.collision_guard.stop()
        if self.mqtt_consumer is not None:
            self.mqtt_consumer.stop()
        if self.ts_writer is not None:
            self.ts_writer.stop()
        if self.ts_repo is not None:
            self.ts_repo.close()
        self.publisher.close()
        self.state_store.close()


def _writer(repo, metrics, store, cfg):
    return StreamWriter(
        repo, metrics, client=store.client,
        max_queue_size=cfg.TIMESCALE_QUEUE_MAXSIZE,
        batch_size=cfg.TIMESCALE_BATCH_SIZE,
        flush_interval=cfg.TIMESCALE_FLUSH_INTERVAL_SEC,
    )


def build_api_container(cfg: Settings = settings) -> ApiContainer:
    state_store = RedisStateStore(cfg.effective_redis_url)
    storage = S3Storage()
    publisher = MQTTPublisher()
    metrics = PrometheusMetrics()

    ts_repo = TimescaleRepository(cfg.effective_database_url) if cfg.TIMESCALEDB_ENABLED else None
    if ts_repo is not None and cfg.TIMESCALEDB_AUTO_INIT_SCHEMA:
        try:
            ts_repo.ensure_schema()
        except Exception:
            logger.warning("Failed to auto-initialize TimescaleDB/PostgreSQL schema during API boot.", exc_info=True)
    ts_writer = None
    mqtt_consumer = None
    collision_guard = None

    if cfg.BACKEND_MODE == "all":
        if ts_repo is not None:
            ts_writer = _writer(ts_repo, metrics, state_store, cfg)
        telemetry_service = TelemetryService(
            state_store=state_store,
            metrics=metrics,
            safety_center_lat=cfg.SAFETY_CENTER_LAT,
            safety_center_lon=cfg.SAFETY_CENTER_LON,
            safety_radius_km=cfg.SAFETY_RADIUS_KM,
            latest_ttl_seconds=cfg.UAV_LATEST_TTL_SECONDS,
            fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
            ts_writer=ts_writer,
        )
        mqtt_consumer = MQTTConsumer(telemetry_service)
        if cfg.COORDINATOR_ENABLED:
            collision_guard = CollisionGuardService(
                state_store=state_store,
                publisher=publisher,
                metrics=metrics,
                fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
            )

    return ApiContainer(
        settings=cfg,
        state_store=state_store,
        storage=storage,
        publisher=publisher,
        metrics=metrics,
        fleet_service=FleetService(
            state_store,
            fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
            ts_repo=ts_repo,
            timescaledb_enabled=cfg.TIMESCALEDB_ENABLED,
        ),
        archive_service=ArchiveService(
            state_store,
            storage,
            ts_repo=ts_repo,
            timescaledb_enabled=cfg.TIMESCALEDB_ENABLED,
        ),
        swarm_service=SwarmService(
            state_store,
            publisher,
            metrics,
            fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
        ),
        ts_repo=ts_repo,
        ts_writer=ts_writer,
        mqtt_consumer=mqtt_consumer,
        collision_guard=collision_guard,
    )


@dataclass
class WorkerContainer:
    settings: Settings
    state_store: RedisStateStore
    publisher: MQTTPublisher
    metrics: PrometheusMetrics
    mqtt_consumer: MQTTConsumer
    ts_repo: TimescaleRepository | None = None
    ts_writer: TimescaleBatchWriter | None = None
    collision_guard: CollisionGuardService | None = None

    def start(self) -> None:
        self.publisher.start()
        if self.ts_writer is not None:
            self.ts_writer.start()
        self.mqtt_consumer.start()
        if self.collision_guard is not None:
            self.collision_guard.start()

    def stop(self) -> None:
        if self.collision_guard is not None:
            self.collision_guard.stop()
        self.mqtt_consumer.stop()
        if self.ts_writer is not None:
            self.ts_writer.stop()
        if self.ts_repo is not None:
            self.ts_repo.close()
        self.publisher.close()
        self.state_store.close()


def build_worker_container(cfg: Settings = settings) -> WorkerContainer:
    state_store = RedisStateStore(cfg.effective_redis_url)
    publisher = MQTTPublisher()
    metrics = PrometheusMetrics()
    ts_repo = TimescaleRepository(cfg.effective_database_url) if cfg.TIMESCALEDB_ENABLED else None
    if ts_repo is not None and cfg.TIMESCALEDB_AUTO_INIT_SCHEMA:
        try:
            ts_repo.ensure_schema()
        except Exception:
            logger.warning("Failed to auto-initialize TimescaleDB/PostgreSQL schema during Worker boot.", exc_info=True)
    ts_writer = _writer(ts_repo, metrics, state_store, cfg) if ts_repo is not None else None

    telemetry_service = TelemetryService(
        state_store=state_store,
        metrics=metrics,
        safety_center_lat=cfg.SAFETY_CENTER_LAT,
        safety_center_lon=cfg.SAFETY_CENTER_LON,
        safety_radius_km=cfg.SAFETY_RADIUS_KM,
        latest_ttl_seconds=cfg.UAV_LATEST_TTL_SECONDS,
        fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
        ts_writer=ts_writer,
    )
    mqtt_consumer = MQTTConsumer(telemetry_service)
    collision_guard = (
        CollisionGuardService(
            state_store=state_store,
            publisher=publisher,
            metrics=metrics,
            fleet_ttl_seconds=cfg.UAV_FLEET_TTL_SECONDS,
        )
        if cfg.COORDINATOR_ENABLED
        else None
    )
    return WorkerContainer(
        settings=cfg,
        state_store=state_store,
        publisher=publisher,
        metrics=metrics,
        mqtt_consumer=mqtt_consumer,
        ts_repo=ts_repo,
        ts_writer=ts_writer,
        collision_guard=collision_guard,
    )
