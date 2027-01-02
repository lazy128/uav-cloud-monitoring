"""Shared outbox for telemetry. Redis 6.2+ with decoded string responses."""
import hashlib
import json
import logging
import time
import uuid

from redis.exceptions import ResponseError

from .timescale_writer import TimescaleBatchWriter, _record_to_row

log = logging.getLogger(__name__)
STREAM = "uav:telemetry:outbox:v1"
GROUP = "postgres"
# Never trim pending records. Admission and the capacity check must be atomic.
APPEND = """
if redis.call('XLEN', KEYS[1]) >= tonumber(ARGV[1]) then return 0 end
redis.call('XADD', KEYS[1], '*', 'row', ARGV[2])
return redis.call('XLEN', KEYS[1])
"""
COLUMNS = "time,uav_id,lat,lon,alt,speed,battery,status,distance_km,event_key"


class StreamWriter(TimescaleBatchWriter):
    """Acknowledge only after commit. A crashed reader's entries remain claimable."""

    def __init__(self, repo, metrics, *, client, **options):
        super().__init__(repo, metrics, **options)
        self.client = client
        self.limit = self._queue.maxsize
        if self.limit < 1:
            raise ValueError("TIMESCALE_QUEUE_MAXSIZE must be positive")
        self.consumer = uuid.uuid4().hex
        self._depth = 0

    @property
    def queue_size(self):
        return self._depth

    def enqueue(self, record):
        row = _record_to_row(record)
        payload = json.dumps([row[0].isoformat(), *row[1:]], allow_nan=False)
        if "\\u0000" in payload or any(abs(row[i]) > 3.4e38 for i in (4, 5, 6, 8)):
            raise ValueError("Invalid PostgreSQL telemetry row")
        size = self.client.eval(APPEND, 1, STREAM, self.limit, payload)
        if not size:
            self.dropped_count += 1
            self._depth = self.limit
            if self.dropped_count % 100 == 1:
                log.error("Outbox at capacity, rejected=%s", self.dropped_count)
            return False
        self._depth = size
        return True

    def _commit(self, entries):
        started = time.monotonic()
        with self._repo.get_pool().connection() as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE TEMP TABLE IF NOT EXISTS replay_buffer "
                            "(LIKE uav_telemetry) ON COMMIT DELETE ROWS")
                with cur.copy(f"COPY replay_buffer ({COLUMNS}) FROM STDIN") as copy:
                    for _, fields in entries:
                        raw = fields["row"]
                        key = hashlib.sha256(raw.encode()).hexdigest()
                        copy.write_row((*json.loads(raw), key))
                cur.execute(f"INSERT INTO uav_telemetry ({COLUMNS}) "
                            f"SELECT {COLUMNS} FROM replay_buffer "
                            "ORDER BY event_key, time ON CONFLICT (event_key, time) DO NOTHING")
                inserted = cur.rowcount
            conn.commit()
        self.written_count += inserted
        self._metrics.observe_batch_write(time.monotonic() - started, inserted)

    def _run(self):
        pending = []
        delay = 0.5
        ready = False
        cursor = "0-0"
        while not self._stop_event.wait(delay if delay > 0.5 else self._flush_interval):
            try:
                if not ready:
                    try:
                        self.client.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
                    except ResponseError as exc:
                        if "BUSYGROUP" not in str(exc):
                            raise
                    ready = True
                self._depth = self.client.xlen(STREAM)
                self._metrics.set_queue_size(self._depth)
                if not pending:
                    cursor, pending, *_ = self.client.xautoclaim(
                        STREAM, GROUP, self.consumer, 15000, cursor, count=self._batch_size)
                while not self._stop_event.is_set():
                    if not pending:
                        result = self.client.xreadgroup(
                            GROUP, self.consumer, {STREAM: ">"}, count=self._batch_size)
                        if not result:
                            break
                        pending = result[0][1]
                    self._commit(pending)
                    ids = [item[0] for item in pending]
                    with self.client.pipeline(transaction=True) as pipe:
                        pipe.xack(STREAM, GROUP, *ids)
                        pipe.xdel(STREAM, *ids)
                        _, _, self._depth = pipe.xlen(STREAM).execute()
                    pending = []
                    self._metrics.set_queue_size(self._depth)
                    if delay > 0.5:
                        log.info("Outbox resumed after retry, remaining=%d", self._depth)
                    delay = 0.5
                    if self._depth < self._batch_size:
                        break
                delay = 0.5
            except Exception as exc:
                ready = False
                self._metrics.inc_batch_flush_error()
                delay = min(8, delay * 2)
                log.warning("Outbox retained %d unacknowledged rows, retry in %ss (%s)",
                            len(pending), delay, type(exc).__name__)
