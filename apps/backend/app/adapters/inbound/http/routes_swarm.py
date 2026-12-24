"""Single-UAV and swarm command HTTP endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
import redis

from .schemas import SwarmCommandRequest, UAVCommand

router = APIRouter(prefix="/api", tags=["swarm"])


@router.post("/uavs/{uav_id}/command")
def send_command(uav_id: str, cmd: UAVCommand, request: Request):
    try:
        return request.app.state.container.swarm_service.send_single_command(
            uav_id=uav_id, command=cmd.command, reason=cmd.reason
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to publish command to MQTT: {exc}")


@router.post("/swarm/commands")
def send_swarm_command(req: SwarmCommandRequest, request: Request):
    try:
        return request.app.state.container.swarm_service.send_swarm_command(
            command=req.command,
            formation=req.formation,
            radius_km=req.radius_km,
            angular_speed=req.angular_speed,
            base_alt=req.base_alt,
            lead_time_sec=req.lead_time_sec,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to publish swarm command: {exc}")
