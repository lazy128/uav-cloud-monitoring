"""Application service for querying active UAV fleet, live paths, and flight history."""
from __future__ import annotations

from typing import Any

from ..domain.downsampling import downsample_points_memory, parse_query_timestamp
from ..ports.state_store import StateStorePort
from ..ports.timeseries import TimeSeriesReaderPort

_NUMERIC_KEYS = ("lat", "lon", "alt", "speed", "battery", "distance_km", "timestamp")


def _coerce_numeric_fields(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for k in _NUMERIC_KEYS:
        if k in out and out[k] is not None:
            try:
                out[k] = float(out[k])
            except (TypeError, ValueError):
                pass
    return out


class FleetService:
    """Provides fleet snapshots, live paths, and historical trajectory queries."""

    def __init__(
        self,
        state_store: StateStorePort,
        *,
        fleet_ttl_seconds: int,
        ts_repo: TimeSeriesReaderPort | None = None,
        timescaledb_enabled: bool = False,
    ) -> None:
        self._store = state_store
        self._fleet_ttl = fleet_ttl_seconds
        self._ts_repo = ts_repo
        self._ts_enabled = timescaledb_enabled

    def list_uavs(self, include_paths: bool = False) -> dict[str, Any]:
        uav_ids = self._store.get_active_uav_ids(self._fleet_ttl)
        if not uav_ids:
            res: dict[str, Any] = {"total": 0, "uavs": []}
            if include_paths:
                res["paths"] = {}
            return res

        states = self._store.get_latest_states(uav_ids)
        cmd_states = self._store.get_command_states(uav_ids)
        paths = self._store.get_paths(uav_ids) if include_paths else {}

        uavs: list[dict[str, Any]] = []
        for uid in uav_ids:
            raw = states.get(uid)
            if not raw:
                continue
            item = _coerce_numeric_fields(raw)
            cmd = cmd_states.get(uid, {})
            if "flight_mode" not in item:
                item["flight_mode"] = cmd.get("flight_mode", "ORBIT")
            if cmd:
                item["last_command_id"] = cmd.get("command_id", "")
                item["last_ack_status"] = cmd.get("ack_status", "")
                if cmd.get("command"):
                    item["last_command"] = cmd.get("command")
            uavs.append(item)
        result: dict[str, Any] = {"total": len(uavs), "uavs": uavs}
        if include_paths:
            result["paths"] = paths
        return result

    def get_uav_path(self, uav_id: str) -> dict[str, Any]:
        points = self._store.get_path(uav_id)
        return {"uav_id": uav_id, "points": len(points), "path": points}

    def get_uav_history(
        self,
        uav_id: str,
        *,
        start: str | None = None,
        end: str | None = None,
        max_points: int = 1000,
    ) -> dict[str, Any]:
        start_ts = parse_query_timestamp(start)
        end_ts = parse_query_timestamp(end)
        if start_ts is not None and end_ts is not None and start_ts > end_ts:
            raise ValueError("start must be <= end")

        if self._ts_enabled and self._ts_repo is not None:
            points = self._ts_repo.query_history(
                uav_id, start_ts=start_ts, end_ts=end_ts, max_points=max_points
            )
            source = "timescaledb"
        else:
            raw_points = self._store.get_path(uav_id)
            filtered = [
                p
                for p in raw_points
                if (start_ts is None or float(p.get("timestamp", 0)) >= start_ts)
                and (end_ts is None or float(p.get("timestamp", 0)) <= end_ts)
            ]
            points = downsample_points_memory(filtered, max_points)
            source = "redis"

        return {
            "uav_id": uav_id,
            "source": source,
            "points_count": len(points),
            "points": points,
        }
