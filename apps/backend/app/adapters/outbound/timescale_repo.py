"""TimescaleDB / PostgreSQL outbound adapter implementing TimeSeriesReaderPort."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from psycopg_pool import ConnectionPool

logger = logging.getLogger("uav.timescale_repo")


def _row_to_point(row: tuple[Any, ...]) -> dict[str, Any]:
    ts_val = row[0]
    epoch = ts_val.timestamp() if isinstance(ts_val, datetime) else float(ts_val)
    return {
        "timestamp": round(epoch, 3),
        "lat": float(row[1]),
        "lon": float(row[2]),
        "alt": float(row[3]),
        "speed": float(row[4]),
        "battery": float(row[5]),
        "status": str(row[6]),
        "distance_km": float(row[7]),
    }


class TimescaleRepository:
    """Portable PostgreSQL/TimescaleDB repository for UAV flight trajectories."""

    def __init__(self, database_url: str, min_size: int = 1, max_size: int = 5) -> None:
        self.database_url = database_url
        self._pool = ConnectionPool(
            conninfo=database_url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"connect_timeout": 3},
            open=True,
        )

    def get_pool(self) -> ConnectionPool:
        return self._pool

    def ping(self) -> bool:
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True

    def ensure_schema(self) -> None:
        """Idempotently initialize uav_telemetry table and index (RDS & TimescaleDB compatible)."""
        ddl_statements = (
            """
            DO $$
            BEGIN
                CREATE EXTENSION IF NOT EXISTS timescaledb;
            EXCEPTION
                WHEN undefined_file OR feature_not_supported OR insufficient_privilege THEN
                    RAISE NOTICE 'TimescaleDB extension unavailable; falling back to standard PostgreSQL table.';
            END
            $$;
            """,
            """
            CREATE TABLE IF NOT EXISTS uav_telemetry (
                time         TIMESTAMPTZ      NOT NULL,
                uav_id       TEXT             NOT NULL,
                lat          DOUBLE PRECISION NOT NULL,
                lon          DOUBLE PRECISION NOT NULL,
                alt          REAL             NOT NULL,
                speed        REAL             NOT NULL,
                battery      REAL             NOT NULL,
                status       TEXT             NOT NULL,
                distance_km  REAL             NOT NULL
            );
            """,
            """
            DO $$
            BEGIN
                PERFORM create_hypertable('uav_telemetry', 'time', if_not_exists => TRUE);
            EXCEPTION
                WHEN undefined_file OR undefined_function OR feature_not_supported THEN
                    RAISE NOTICE 'create_hypertable unavailable; using standard PostgreSQL table uav_telemetry.';
            END
            $$;
            """,
            """
            ALTER TABLE uav_telemetry ADD COLUMN IF NOT EXISTS event_key TEXT;
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uav_event_key_time
                ON uav_telemetry (event_key, time);
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_uav_telemetry_uav_time
                ON uav_telemetry (uav_id, time DESC);
            """,
        )
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                for stmt in ddl_statements:
                    cur.execute(stmt)
            conn.commit()

    def get_full_trajectory(self, uav_id: str) -> list[dict[str, Any]]:
        sql = """
            SELECT time, lat, lon, alt, speed, battery, status, distance_km
            FROM uav_telemetry
            WHERE uav_id = %s
            ORDER BY time ASC
        """
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (uav_id,))
                rows = cur.fetchall()
        return [_row_to_point(r) for r in rows]

    def query_history(
        self,
        uav_id: str,
        start_ts: float | None = None,
        end_ts: float | None = None,
        max_points: int = 1000,
    ) -> list[dict[str, Any]]:
        conditions = ["uav_id = %s"]
        params: list[Any] = [uav_id]
        if start_ts is not None:
            conditions.append("time >= %s")
            params.append(datetime.fromtimestamp(start_ts, tz=timezone.utc))
        if end_ts is not None:
            conditions.append("time <= %s")
            params.append(datetime.fromtimestamp(end_ts, tz=timezone.utc))
        where_clause = " AND ".join(conditions)

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*),
                           EXTRACT(EPOCH FROM MIN(time)),
                           EXTRACT(EPOCH FROM MAX(time))
                    FROM uav_telemetry
                    WHERE {where_clause}
                    """,
                    params,
                )
                count, min_epoch, max_epoch = cur.fetchone()
                if not count:
                    return []

                if max_points <= 0 or count <= max_points or min_epoch == max_epoch:
                    cur.execute(
                        f"""
                        SELECT time, lat, lon, alt, speed, battery, status, distance_km
                        FROM uav_telemetry
                        WHERE {where_clause}
                        ORDER BY time ASC
                        """,
                        params,
                    )
                    return [_row_to_point(r) for r in cur.fetchall()]

                span = max(float(max_epoch) - float(min_epoch), 1e-6)
                bucket_seconds = span / max(max_points - 1, 1)
                cur.execute(
                    f"""
                    WITH bucketed AS (
                        SELECT
                            FLOOR((EXTRACT(EPOCH FROM time) - %s) / %s)::BIGINT AS bucket_id,
                            time, lat, lon, alt, speed, battery, status, distance_km
                        FROM uav_telemetry
                        WHERE {where_clause}
                    )
                    SELECT DISTINCT ON (bucket_id)
                        time, lat, lon, alt, speed, battery, status, distance_km
                    FROM bucketed
                    ORDER BY bucket_id ASC, time ASC
                    """,
                    [float(min_epoch), bucket_seconds, *params],
                )
                return [_row_to_point(r) for r in cur.fetchall()]

    def close(self) -> None:
        self._pool.close()
