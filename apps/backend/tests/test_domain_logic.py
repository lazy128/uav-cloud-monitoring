"""Unit tests for domain logic: geofence, collision detection, swarm planner, downsampling, ACK rank."""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.domain.collision import detect_collision_pairs
from app.domain.downsampling import downsample_points_memory, parse_query_timestamp
from app.domain.geofence import check_corridor, haversine_km
from app.domain.models import should_apply_ack
from app.domain.swarm import build_swarm_assignments


def test_geofence_corridor_and_haversine():
    assert haversine_km(10.7725, 106.6578, 10.7725, 106.6578) == 0.0
    status, dist = check_corridor(10.7725, 106.6578, 10.7725, 106.6578, 1.2)
    assert status == "SAFE" and dist == 0.0
    status_out, _ = check_corridor(10.85, 106.75, 10.7725, 106.6578, 1.2)
    assert status_out == "WARNING_OFF_TRACK"


def test_collision_detection_3d_thresholds():
    states = [
        {"uav_id": "UAV-01", "lat": 10.7725, "lon": 106.6578, "alt": 60.0, "flight_mode": "ORBIT"},
        {"uav_id": "UAV-02", "lat": 10.7726, "lon": 106.6578, "alt": 65.0, "flight_mode": "ORBIT"},  # ~11m horiz, 5m vert -> collide
        {"uav_id": "UAV-03", "lat": 10.7726, "lon": 106.6578, "alt": 95.0, "flight_mode": "ORBIT"},  # >15m vert -> safe
        {"uav_id": "UAV-04", "lat": 10.7725, "lon": 106.6578, "alt": 0.0, "flight_mode": "RTH"},     # grounded -> skip
        {"uav_id": "UAV-05", "lat": 10.7725, "lon": 106.6578, "alt": 1.5, "flight_mode": "LAND"},    # landing -> skip
    ]
    pairs = detect_collision_pairs(states, now=1000.0)
    assert len(pairs) == 1
    assert pairs[0].uav_a == "UAV-02"
    assert pairs[0].uav_b == "UAV-01"
    assert pairs[0].cmd_a["altitude_delta_m"] > 0
    assert pairs[0].cmd_b["altitude_delta_m"] < 0


def test_swarm_assignments_rth_and_formations():
    rth = build_swarm_assignments("SWARM_RTH", ["UAV-02", "UAV-01"], base_alt=60.0)
    assert rth["UAV-01"]["target_alt"] == 60.0
    assert rth["UAV-02"]["target_alt"] == 70.0

    circle = build_swarm_assignments("FORMATION_SYNC", ["UAV-01", "UAV-02"], formation="CIRCLE", radius_km=0.5)
    assert circle["UAV-01"]["radius_km"] == 0.5
    assert circle["UAV-02"]["phase_rad"] > 0

    vshape = build_swarm_assignments("FORMATION_SYNC", ["UAV-01", "UAV-02", "UAV-03", "UAV-04", "UAV-05"], formation="V_SHAPE", radius_km=0.5)
    assert len(vshape) == 5
    assert all(0.0 < a["radius_km"] < 1.2 for a in vshape.values())

    vshape_50 = build_swarm_assignments("FORMATION_SYNC", [f"STRESS-{i:03d}" for i in range(1, 51)], formation="V_SHAPE", radius_km=0.5)
    assert len(vshape_50) == 50
    assert all(0.0 < a["radius_km"] < 1.2 for a in vshape_50.values())


def test_downsampling_and_timestamp_parsing():
    assert parse_query_timestamp("2026-11-29T00:00:00Z") is not None
    assert parse_query_timestamp("1700000000") == 1700000000.0
    pts = [{"i": i} for i in range(100)]
    ds = downsample_points_memory(pts, 10)
    assert len(ds) == 10
    assert ds[0]["i"] == 0 and ds[-1]["i"] == 99


def test_ack_monotonic_transitions():
    assert should_apply_ack("c1", "SENT", "c1", "ACCEPTED") is True
    assert should_apply_ack("c1", "ACCEPTED", "c1", "COMPLETED") is True
    assert should_apply_ack("c1", "COMPLETED", "c1", "ACCEPTED") is False
    assert should_apply_ack("c1", "COMPLETED", "c2", "SENT") is True
