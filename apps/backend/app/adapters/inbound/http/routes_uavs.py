"""UAV fleet, live path, and historical trajectory HTTP endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
import redis

router = APIRouter(prefix="/api", tags=["uavs"])


@router.get("/uavs")
def list_uavs(request: Request, include_paths: bool = Query(default=False)):
    try:
        return request.app.state.container.fleet_service.list_uavs(include_paths=include_paths)
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")


@router.get("/uavs/{uav_id}/path")
def get_uav_path(uav_id: str, request: Request):
    try:
        return request.app.state.container.fleet_service.get_uav_path(uav_id)
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")


@router.get("/uavs/{uav_id}/history")
def get_uav_history(
    uav_id: str,
    request: Request,
    start: str | None = Query(default=None, description="Start epoch seconds or ISO-8601 timestamp"),
    end: str | None = Query(default=None, description="End epoch seconds or ISO-8601 timestamp"),
    max_points: int = Query(default=1000, ge=1, le=20000),
):
    try:
        return request.app.state.container.fleet_service.get_uav_history(
            uav_id, start=start, end=end, max_points=max_points
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid query parameters: {exc}")
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"TimescaleDB query failed: {exc}")
