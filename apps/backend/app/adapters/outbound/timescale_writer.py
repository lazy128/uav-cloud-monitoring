"""Async queued batch writer for TimescaleDB / PostgreSQL."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import queue
import threading
import time
from typing import Any

from ...ports.metrics import MetricsRecorderPort
from .timescale_repo import TimescaleRepository

logger = logging.getLogger("uav.timescale_writer")


def _record_to_row(record: dict[str, Any]) -> tuple[Any, ...]:
    ts = float(record.get("timestamp", time.time()))
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return (
        dt,
        str(record["uav_id"]),
        float(record["lat"]),
        float(record["lon"]),
        float(record["alt"]),
        float(record.get("speed", 0.0)),
        float(record.get("battery", 100.0)),
        str(record.get("status", "SAFE")),
        float(record.get("distance_km", 0.0)),
    )


class TimescaleBatchWriter:
    """Non-blocking bounded-queue batch writer for UAV telemetry."""

    COPY_SQL = (
        "COPY uav_telemetry "
        "(time, uav_id, lat, lon, alt, speed, battery, status, distance_km) "
        "FROM STDIN"
    )

    def __init__(
        self,
        repo: TimescaleRepository,
        metrics: MetricsRecorderPort,
        *,
        max_queue_size: int = 10000,
        batch_size: int = 200,
        flush_interval: float = 0.5,
    ) -> None:
        self._repo = repo
        self._metrics = metrics
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max_queue_size)
        self._batch_size = max(1, batch_size)
        self._flush_interval = max(0.05, flush_interval)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.dropped_count = 0
        self.written_count = 0

    @property
    def queue_size(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="timescale-writer", daemon=True)
        self._thread.start()
        logger.info("TimescaleBatchWriter started (batch=%d, interval=%.2fs)", self._batch_size, self._flush_interval)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        logger.info("TimescaleBatchWriter stopped (written=%d, dropped=%d)", self.written_count, self.dropped_count)

    def enqueue(self, record: dict[str, Any]) -> bool:
        try:
            self._queue.put_nowait(record)
            return True
        except queue.Full:
            self.dropped_count += 1
            if self.dropped_count % 100 == 1:
                logger.warning("TimescaleBatchWriter queue full; total dropped=%d", self.dropped_count)
            return False

    def _run(self) -> None:
        batch: list[tuple[Any, ...]] = []
        last_flush = time.monotonic()

        while not self._stop_event.is_set() or not self._queue.empty():
            timeout = max(0.01, self._flush_interval - (time.monotonic() - last_flush))
            try:
                item = self._queue.get(timeout=timeout)
                batch.append(_record_to_row(item))
                while len(batch) < self._batch_size:
                    try:
                        batch.append(_record_to_row(self._queue.get_nowait()))
                    except queue.Empty:
                        break
            except queue.Empty:
                pass

            now = time.monotonic()
            should_flush = (
                len(batch) >= self._batch_size
                or (batch and (now - last_flush >= self._flush_interval or self._stop_event.is_set()))
            )
            if should_flush:
                delay = 0.25
                while not self._flush_batch(batch):
                    if self._stop_event.wait(delay):
                        return
                    delay = min(8, delay * 2)
                batch = []
                last_flush = time.monotonic()

        if batch:
            self._flush_batch(batch)

    def _flush_batch(self, batch: list[tuple[Any, ...]]) -> bool:
        if not batch:
            return True
        started = time.perf_counter()
        try:
            with self._repo.get_pool().connection() as conn:
                with conn.cursor() as cur:
                    with cur.copy(self.COPY_SQL) as copy:
                        for row in batch:
                            copy.write_row(row)
                conn.commit()
            self.written_count += len(batch)
            self._metrics.observe_batch_write(time.perf_counter() - started, len(batch))
            self._metrics.set_queue_size(self._queue.qsize())
            return True
        except Exception as exc:
            self._metrics.inc_batch_flush_error()
            logger.error("Failed to flush %d telemetry rows to TimescaleDB: %s", len(batch), exc)
            return False
