"""Flight log archiving and cold object storage HTTP endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import redis

router = APIRouter(prefix="/api", tags=["logs"])


@router.post("/logs/archive/{uav_id}")
def archive_flight_log(uav_id: str, request: Request):
    try:
        return request.app.state.container.archive_service.archive_flight_log(uav_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Archive failed: {exc}")


@router.get("/logs")
def list_archived_logs(request: Request):
    try:
        return request.app.state.container.archive_service.list_logs()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to list logs: {exc}")


@router.get("/logs/{filename}")
def get_archived_log_content(filename: str, request: Request):
    try:
        return request.app.state.container.archive_service.get_log(filename)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Log file not found or unreadable: {exc}")
