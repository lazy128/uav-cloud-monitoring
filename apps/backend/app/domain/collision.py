"""Pure 3D proximity detection and opposite-altitude avoidance pair generation."""
from __future__ import annotations

import time
import uuid

from .geofence import haversine_km
from .models import CollisionPairCommand


def detect_collision_pairs(
    uav_states: list[dict],
    *,
    horiz_threshold_m: float = 50.0,
    vert_threshold_m: float = 15.0,
    avoid_delta_m: float = 15.0,
    avoid_duration_sec: float = 8.0,
    now: float | None = None,
) -> list[CollisionPairCommand]:
    """Return avoidance command pairs for all UAV pairs within 3D separation thresholds."""
    ts = now if now is not None else time.time()
    airborne = [
        s
        for s in uav_states
        if float(s.get("alt", 0.0)) > 2.0
        and str(s.get("flight_mode", "")).upper() != "LAND"
    ]
    pairs: list[CollisionPairCommand] = []
    n = len(airborne)
    for i in range(n):
        a = airborne[i]
        for j in range(i + 1, n):
            b = airborne[j]
            horiz_m = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) * 1000.0
            if horiz_m >= horiz_threshold_m:
                continue
            vert_m = abs(a["alt"] - b["alt"])
            if vert_m >= vert_threshold_m:
                continue

            high, low = (a, b) if a["alt"] >= b["alt"] else (b, a)
            cmd_high = {
                "command": "AVOID_VECTOR",
                "command_id": f"avoid-{uuid.uuid4().hex[:8]}",
                "uav_id": high["uav_id"],
                "altitude_delta_m": avoid_delta_m,
                "duration_sec": avoid_duration_sec,
                "reason": f"PROXIMITY_{low['uav_id']}_{horiz_m:.1f}m",
                "timestamp": ts,
            }
            cmd_low = {
                "command": "AVOID_VECTOR",
                "command_id": f"avoid-{uuid.uuid4().hex[:8]}",
                "uav_id": low["uav_id"],
                "altitude_delta_m": -avoid_delta_m,
                "duration_sec": avoid_duration_sec,
                "reason": f"PROXIMITY_{high['uav_id']}_{horiz_m:.1f}m",
                "timestamp": ts,
            }
            pairs.append(
                CollisionPairCommand(
                    uav_a=high["uav_id"],
                    uav_b=low["uav_id"],
                    horiz_m=horiz_m,
                    vert_m=vert_m,
                    cmd_a=cmd_high,
                    cmd_b=cmd_low,
                )
            )
    return pairs
