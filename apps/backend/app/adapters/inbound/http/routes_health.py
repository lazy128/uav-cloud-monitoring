"""Health and readiness HTTP endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import redis

router = APIRouter(tags=["health"])


@router.get("/health/live")
def liveness_check(request: Request):
    return {"status": "alive", "mode": request.app.state.container.settings.BACKEND_MODE}


@router.get("/health/ready")
def readiness_check(request: Request):
    container = request.app.state.container
    try:
        container.state_store.ping()
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")

    ts_status = "disabled"
    ts_ok = True
    if container.settings.TIMESCALEDB_ENABLED:
        if container.ts_repo is None:
            raise HTTPException(status_code=503, detail="TimescaleDB repository not initialized")
        try:
            container.ts_repo.ping()
            ts_status = "connected"
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"TimescaleDB unavailable: {exc}")

    pub_ok = bool(getattr(container.publisher, "is_connected", False))
    s3_ok = container.storage.health_check() if container.storage is not None else False
    checks: dict[str, bool] = {"redis": True, "mqtt_publisher": pub_ok}
    if container.settings.TIMESCALEDB_ENABLED:
        checks["timescaledb"] = ts_ok

    return {
        "status": "ready" if s3_ok else "degraded",
        "checks": checks,
        "redis": "connected",
        "timescaledb": ts_status,
        "minio": "connected" if s3_ok else "degraded",
    }


@router.get("/health")
def health_check(request: Request):
    return readiness_check(request)
