"""Application service for archiving flight trajectories to cold object storage."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..ports.state_store import StateStorePort
from ..ports.storage import ObjectStoragePort
from ..ports.timeseries import TimeSeriesReaderPort


class ArchiveService:
    """Exports full UAV trajectories to MinIO/S3 and reads archived logs."""

    def __init__(
        self,
        state_store: StateStorePort,
        storage: ObjectStoragePort,
        *,
        ts_repo: TimeSeriesReaderPort | None = None,
        timescaledb_enabled: bool = False,
    ) -> None:
        self._store = state_store
        self._storage = storage
        self._ts_repo = ts_repo
        self._ts_enabled = timescaledb_enabled

    def archive_flight_log(self, uav_id: str) -> dict[str, Any]:
        if self._ts_enabled and self._ts_repo is not None:
            points = self._ts_repo.get_full_trajectory(uav_id)
            source = "timescaledb"
        else:
            points = self._store.get_path(uav_id)
            source = "redis"

        if not points:
            raise LookupError(f"No flight data found for {uav_id}")

        now_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"{uav_id}_{now_str}.json"
        payload = {
            "uav_id": uav_id,
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "points_count": len(points),
            "points": points,
        }
        stored_name = self._storage.upload_json(filename, payload)
        return {
            "message": "Flight log archived successfully",
            "filename": stored_name,
            "points_count": len(points),
            "source": source,
        }

    def list_logs(self) -> dict[str, Any]:
        files = self._storage.list_files()
        return {"count": len(files), "logs": files}

    def get_log(self, filename: str) -> dict[str, Any]:
        return self._storage.get_json(filename)
