"""Pure domain models and ACK state helpers (zero infrastructure imports)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ACK_RANK: dict[str, int] = {
    "SENT": 1,
    "ACCEPTED": 2,
    "COMPLETED": 3,
    "REJECTED": 3,
}


def should_apply_ack(
    existing_command_id: str | None,
    existing_status: str | None,
    incoming_command_id: str | None,
    incoming_status: str,
) -> bool:
    """Enforce monotonic ACK transitions (SENT -> ACCEPTED -> COMPLETED/REJECTED) per command_id."""
    if not existing_command_id or existing_command_id != incoming_command_id:
        return True
    old_rank = ACK_RANK.get(str(existing_status or "").upper(), 0)
    new_rank = ACK_RANK.get(incoming_status.upper(), 0)
    return new_rank >= old_rank


@dataclass(slots=True)
class CollisionPairCommand:
    """Pair of opposite-altitude avoidance commands for two proximate UAVs."""

    uav_a: str
    uav_b: str
    horiz_m: float
    vert_m: float
    cmd_a: dict[str, Any] = field(default_factory=dict)
    cmd_b: dict[str, Any] = field(default_factory=dict)
