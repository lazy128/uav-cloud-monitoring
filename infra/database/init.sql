DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS timescaledb;
EXCEPTION
    WHEN undefined_file OR feature_not_supported OR insufficient_privilege THEN
        RAISE NOTICE 'TimescaleDB extension unavailable; falling back to standard PostgreSQL table.';
END
$$;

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

DO $$
BEGIN
    PERFORM create_hypertable('uav_telemetry', 'time', if_not_exists => TRUE);
EXCEPTION
    WHEN undefined_file OR undefined_function OR feature_not_supported THEN
        RAISE NOTICE 'create_hypertable unavailable; using standard PostgreSQL table uav_telemetry.';
END
$$;

ALTER TABLE uav_telemetry ADD COLUMN IF NOT EXISTS event_key TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS uav_event_key_time
    ON uav_telemetry (event_key, time);

CREATE INDEX IF NOT EXISTS idx_uav_telemetry_uav_time
    ON uav_telemetry (uav_id, time DESC);
