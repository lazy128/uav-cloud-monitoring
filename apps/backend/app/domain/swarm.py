"""Pure swarm formation and layered RTH assignment planner."""
from __future__ import annotations

import math
from typing import Any


def build_swarm_assignments(
    command: str,
    uav_ids: list[str],
    formation: str = "CIRCLE",
    radius_km: float = 0.5,
    angular_speed: float = 0.08,
    base_alt: float = 60.0,
) -> dict[str, dict[str, Any]]:
    """Compute per-UAV assignments for SWARM_RTH or FORMATION_SYNC."""
    ordered = sorted(uav_ids)
    n = max(1, len(ordered))
    assignments: dict[str, dict[str, Any]] = {}
    if command == "SWARM_RTH":
        for idx, uid in enumerate(ordered):
            assignments[uid] = {"target_alt": round(base_alt + idx * 10.0, 2)}
        return assignments

    if formation == "V_SHAPE":
        center_r = max(0.25, min(0.85, radius_km))
        max_rank = max(1, len(ordered) // 2)
        arm_span = min(0.38, center_r * 0.7)
        step = arm_span / max_rank
        for idx, uid in enumerate(ordered):
            rank = (idx + 1) // 2
            side = 0 if idx == 0 else (-1 if idx % 2 == 1 else 1)
            east_km = (arm_span * 0.5) - rank * step
            north_km = center_r + side * rank * step * 0.85
            r_km = max(0.08, math.hypot(east_km, north_km))
            phase_rad = math.atan2(east_km, north_km)
            assignments[uid] = {
                "phase_rad": round(phase_rad, 4),
                "radius_km": round(r_km, 4),
                "angular_speed": angular_speed,
                "target_alt": round(base_alt + rank * 3.0, 2),
            }
        return assignments

    for idx, uid in enumerate(ordered):
        assignments[uid] = {
            "phase_rad": round((2.0 * math.pi * idx) / n, 4),
            "radius_km": radius_km,
            "angular_speed": angular_speed,
            "target_alt": base_alt,
        }
    return assignments
