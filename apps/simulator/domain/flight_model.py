"""
flight_model.py
===============
Toan hoc quy dao bay va mo hinh trang thai vat ly cua UAV.
Tach biet hoan toan khoi ket noi mang (Zero network/MQTT dependencies).
"""

import math
import re
import threading
import time
from typing import Any, Dict, Optional


def _uav_index(uav_id: str) -> int:
    """Extract 0-based index from trailing digits of uav_id (e.g. UAV-01 -> 0)."""
    match = re.search(r"(\d+)$", uav_id or "")
    if not match:
        return 0
    return max(0, int(match.group(1)) - 1)


class UAVFlightModel:
    """Mo hinh toan hoc quy dao bay va state machine dieu khien cua UAV."""

    # Toa do trung tam: DH Bach Khoa TP.HCM (Quan 10)
    DEFAULT_CENTER_LAT = 10.7725
    DEFAULT_CENTER_LON = 106.6578
    SAFE_RADIUS_KM = 1.2  # Ban kinh hanh lang an toan chuan cua do an

    VALID_MODES = ("ORBIT", "FORMATION", "AVOID", "RTH", "HOVER", "LAND")

    def __init__(
        self,
        uav_id: str,
        is_deviant: bool = False,
        center_lat: float = DEFAULT_CENTER_LAT,
        center_lon: float = DEFAULT_CENTER_LON,
        orbit_radius_km: float = 0.6,
        altitude_m: float = 60.0,
        speed_kmh: float = 40.0,
        initial_battery: float = 100.0,
        initial_angle_deg: float = 0.0,
    ):
        self._lock = threading.RLock()
        self.uav_id = uav_id
        self.is_deviant = is_deviant
        self.center_lat = center_lat
        self.center_lon = center_lon
        self.base_radius_km = orbit_radius_km
        self.current_radius_km = orbit_radius_km
        self.base_altitude_m = altitude_m
        self.altitude_m = altitude_m
        self.base_speed_kmh = speed_kmh
        self.speed_kmh = speed_kmh
        self.battery = initial_battery
        self.angle_rad = math.radians(initial_angle_deg)

        # Neu la UAV vi pham hanh lang an toan, tang dan ban kinh de bay vuot moc 1.2km
        self.drift_rate_km_per_sec = 0.05 if is_deviant else 0.0

        # Command state machine
        self.flight_mode = "ORBIT"
        self.active_command_id: Optional[str] = None
        self.active_command_name: Optional[str] = None
        self._command_completed_emitted = False
        self._pending_acks: list[Dict[str, Any]] = []

        # RTH parameters
        self.rth_target_alt_m: float = altitude_m
        self.rth_speed_kmh: float = max(speed_kmh, 60.0)

        # Formation parameters
        self.formation_execute_at: float = 0.0
        self.formation_base_angle_rad: float = self.angle_rad
        self.formation_radius_km: float = orbit_radius_km
        self.formation_alt_m: float = altitude_m
        self.formation_omega: float = 0.025

        # Anti-collision avoid parameters
        self._pre_avoid_mode: str = "ORBIT"
        self.avoid_offset_m: float = 0.0
        self.avoid_remaining_sec: float = 0.0

    def _mark_completed(self, now_ts: float) -> None:
        if self.active_command_id and not self._command_completed_emitted:
            self._command_completed_emitted = True
            self._pending_acks.append(
                {
                    "command_id": self.active_command_id,
                    "uav_id": self.uav_id,
                    "command": self.active_command_name or self.flight_mode,
                    "flight_mode": self.flight_mode,
                    "ack_status": "COMPLETED",
                    "timestamp": round(now_ts, 3),
                }
            )

    def pop_completed_acks(self) -> list[Dict[str, Any]]:
        with self._lock:
            acks = list(self._pending_acks)
            self._pending_acks.clear()
            return acks

    def apply_command(self, cmd: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """Ap dung lenh dieu khien tu Cloud va tra ve ban tin ACK (ACCEPTED/REJECTED)."""
        with self._lock:
            now_ts = time.time() if now is None else float(now)
            target_uavs = cmd.get("target_uavs")
            if isinstance(target_uavs, list) and self.uav_id not in target_uavs:
                return None

            command = str(cmd.get("command") or "").strip().upper()
            command_id = str(cmd.get("command_id") or f"cmd-{int(now_ts * 1000)}")
            params = cmd.get("params") if isinstance(cmd.get("params"), dict) else {}
            assignments = cmd.get("assignments") if isinstance(cmd.get("assignments"), dict) else {}

            if command == "HOVER":
                self.avoid_offset_m = 0.0
                self.avoid_remaining_sec = 0.0
                self.is_deviant = False
                self.drift_rate_km_per_sec = 0.0
                self.flight_mode = "HOVER"
                self.speed_kmh = 0.0

            elif command == "LAND":
                self.avoid_offset_m = 0.0
                self.avoid_remaining_sec = 0.0
                self.is_deviant = False
                self.drift_rate_km_per_sec = 0.0
                self.flight_mode = "LAND"
                self.speed_kmh = 0.0

            elif command in ("RTH", "SWARM_RTH"):
                self.avoid_offset_m = 0.0
                self.avoid_remaining_sec = 0.0
                self.is_deviant = False
                self.drift_rate_km_per_sec = 0.0
                assign = assignments.get(self.uav_id, {}) if isinstance(assignments.get(self.uav_id), dict) else {}
                if "target_alt" in assign:
                    target_alt = float(assign["target_alt"])
                elif command == "SWARM_RTH":
                    target_alt = 60.0 + _uav_index(self.uav_id) * 10.0
                else:
                    target_alt = max(50.0, self.altitude_m)
                self.rth_target_alt_m = target_alt
                self.rth_speed_kmh = float(params.get("speed_kmh", max(self.base_speed_kmh, 60.0)))
                self.flight_mode = "RTH"

            elif command == "FORMATION_SYNC":
                self.avoid_offset_m = 0.0
                self.avoid_remaining_sec = 0.0
                self.is_deviant = False
                self.drift_rate_km_per_sec = 0.0
                assign = assignments.get(self.uav_id, {}) if isinstance(assignments.get(self.uav_id), dict) else {}
                phase_rad = float(assign.get("phase_rad", self.angle_rad))
                target_radius_km = float(assign.get("radius_km", self.base_radius_km))
                target_alt = float(assign.get("target_alt", self.base_altitude_m))
                angular_speed = float(assign.get("angular_speed", 0.08))
                exec_at = float(cmd.get("execute_at") or now_ts)

                self.formation_base_angle_rad = phase_rad
                self.formation_radius_km = max(0.05, target_radius_km)
                self.formation_alt_m = max(10.0, target_alt)
                self.formation_omega = angular_speed
                self.formation_execute_at = exec_at
                self.flight_mode = "FORMATION"

            elif command == "AVOID_VECTOR":
                if self.flight_mode == "LAND" or self.altitude_m <= 2.0:
                    return {
                        "command_id": command_id,
                        "uav_id": self.uav_id,
                        "command": command,
                        "flight_mode": self.flight_mode,
                        "ack_status": "REJECTED",
                        "timestamp": round(now_ts, 3),
                    }
                if self.flight_mode != "AVOID":
                    self._pre_avoid_mode = self.flight_mode
                delta = float(cmd.get("altitude_delta_m", 15.0))
                self.avoid_offset_m = max(10.0 - self.altitude_m, delta)
                self.avoid_remaining_sec = max(0.5, float(cmd.get("duration_sec", 8.0)))
                self.flight_mode = "AVOID"

            elif command == "RESUME":
                self.avoid_offset_m = 0.0
                self.avoid_remaining_sec = 0.0
                self.is_deviant = False
                self.drift_rate_km_per_sec = 0.0
                self.flight_mode = "ORBIT"
                self.speed_kmh = self.base_speed_kmh

            else:
                return {
                    "command_id": command_id,
                    "uav_id": self.uav_id,
                    "command": command or "UNKNOWN",
                    "flight_mode": self.flight_mode,
                    "ack_status": "REJECTED",
                    "timestamp": round(now_ts, 3),
                }

            self.active_command_id = command_id
            self.active_command_name = command
            self._command_completed_emitted = False
            return {
                "command_id": command_id,
                "uav_id": self.uav_id,
                "command": command,
                "flight_mode": self.flight_mode,
                "ack_status": "ACCEPTED",
                "timestamp": round(now_ts, 3),
            }

    def _step_orbit_horizontal(self, dt: float) -> None:
        speed_ms = (self.speed_kmh * 1000.0) / 3600.0
        radius_m = max(self.current_radius_km * 1000.0, 100.0)
        omega = speed_ms / radius_m
        self.angle_rad = (self.angle_rad + omega * dt) % (2 * math.pi)
        if self.is_deviant:
            self.current_radius_km += self.drift_rate_km_per_sec * dt
            if self.current_radius_km > 1.8:
                self.drift_rate_km_per_sec = -0.03
            elif self.current_radius_km < 1.3:
                self.drift_rate_km_per_sec = 0.03
        else:
            rad_err = self.base_radius_km - self.current_radius_km
            self.current_radius_km += max(-0.06 * dt, min(0.06 * dt, rad_err))
            alt_err = self.base_altitude_m - self.altitude_m
            self.altitude_m += max(-12.0 * dt, min(12.0 * dt, alt_err))

    def _step_rth_motion(self, dt: float, now_ts: float, allow_complete: bool = True) -> None:
        if self.current_radius_km >= 0.02:
            self.speed_kmh = self.rth_speed_kmh
            alt_diff = self.rth_target_alt_m - self.altitude_m
            max_alt_step = 15.0 * dt
            self.altitude_m += max(-max_alt_step, min(max_alt_step, alt_diff))
            self.current_radius_km = max(0.0, self.current_radius_km - (self.speed_kmh / 3600.0) * dt)
        if self.current_radius_km < 0.02:
            self.current_radius_km = max(0.0, self.current_radius_km - 0.005 * dt)
            self.speed_kmh = 0.0
            self.altitude_m = max(0.0, self.altitude_m - 15.0 * dt)
            if self.altitude_m <= 0.0:
                self.current_radius_km = 0.0
                if allow_complete:
                    self._mark_completed(now_ts)

    def _step_formation_motion(self, dt: float, now_ts: float, allow_complete: bool = True) -> None:
        if now_ts < self.formation_execute_at:
            self.angle_rad = (self.angle_rad + self.formation_omega * dt) % (2 * math.pi)
            self.speed_kmh = max(
                5.0,
                abs(self.formation_omega) * max(self.current_radius_km * 1000.0, 50.0) * 3.6,
            )
            return

        desired_angle = (
            self.formation_base_angle_rad + self.formation_omega * (now_ts - self.formation_execute_at)
        ) % (2 * math.pi)
        angle_err = ((desired_angle - self.angle_rad + math.pi) % (2 * math.pi)) - math.pi
        omega_cmd = self.formation_omega + max(-0.45, min(0.45, 1.2 * angle_err))
        self.angle_rad = (self.angle_rad + omega_cmd * dt) % (2 * math.pi)

        rad_err = self.formation_radius_km - self.current_radius_km
        self.current_radius_km += max(-0.08 * dt, min(0.08 * dt, rad_err))

        alt_err = self.formation_alt_m - self.altitude_m
        self.altitude_m += max(-12.0 * dt, min(12.0 * dt, alt_err))

        self.speed_kmh = max(
            5.0,
            abs(omega_cmd) * max(self.current_radius_km * 1000.0, 50.0) * 3.6,
        )
        if (
            allow_complete
            and abs(angle_err) < 0.06
            and abs(self.formation_radius_km - self.current_radius_km) < 0.02
            and abs(self.formation_alt_m - self.altitude_m) < 2.0
        ):
            self._mark_completed(now_ts)

    def step(self, dt: float = 1.0, now: Optional[float] = None) -> Dict[str, Any]:
        """Tinh toan trang thai ke tiep sau khoang thoi gian dt (giay)."""
        with self._lock:
            now_ts = time.time() if now is None else float(now)

            if self.flight_mode == "AVOID":
                if self._pre_avoid_mode == "HOVER":
                    self.speed_kmh = 0.0
                elif self._pre_avoid_mode == "RTH":
                    self._step_rth_motion(dt, now_ts, allow_complete=False)
                elif self._pre_avoid_mode == "FORMATION":
                    self._step_formation_motion(dt, now_ts, allow_complete=False)
                else:
                    self._step_orbit_horizontal(dt)

                self.avoid_remaining_sec -= dt
                if self.avoid_remaining_sec <= 0.0:
                    self.avoid_remaining_sec = 0.0
                    self.avoid_offset_m = 0.0
                    self.flight_mode = self._pre_avoid_mode
                    self._mark_completed(now_ts)
                    current_alt = self.altitude_m + (
                        math.sin(self.angle_rad * 2) * 3.0 if self.flight_mode == "ORBIT" else 0.0
                    )
                else:
                    current_alt = max(10.0, self.altitude_m + self.avoid_offset_m)

            elif self.flight_mode == "HOVER":
                self.speed_kmh = 0.0
                current_alt = self.altitude_m
                self._mark_completed(now_ts)

            elif self.flight_mode == "LAND":
                self.speed_kmh = 0.0
                self.altitude_m = max(0.0, self.altitude_m - 15.0 * dt)
                current_alt = self.altitude_m
                if self.altitude_m <= 0.0:
                    self._mark_completed(now_ts)

            elif self.flight_mode == "RTH":
                self._step_rth_motion(dt, now_ts, allow_complete=True)
                current_alt = self.altitude_m

            elif self.flight_mode == "FORMATION":
                self._step_formation_motion(dt, now_ts, allow_complete=True)
                current_alt = self.altitude_m

            else:
                self._step_orbit_horizontal(dt)
                current_alt = self.altitude_m + math.sin(self.angle_rad * 2) * 3.0
                if (
                    self.active_command_name == "RESUME"
                    and abs(self.current_radius_km - self.base_radius_km) < 0.02
                    and abs(self.altitude_m - self.base_altitude_m) < 2.0
                ):
                    self._mark_completed(now_ts)

            # Chuyen doi toa do cuc (r, angle) sang GPS (lat, lon)
            km_per_deg_lat = 111.32
            km_per_deg_lon = 111.32 * math.cos(math.radians(self.center_lat))

            delta_north_km = self.current_radius_km * math.cos(self.angle_rad)
            delta_east_km = self.current_radius_km * math.sin(self.angle_rad)

            current_lat = self.center_lat + (delta_north_km / km_per_deg_lat)
            current_lon = self.center_lon + (delta_east_km / km_per_deg_lon)

            drain = 0.002 if current_alt <= 0.0 else 0.01
            self.battery = max(0.0, self.battery - drain * dt)

            return {
                "uav_id": self.uav_id,
                "timestamp": now_ts,
                "lat": round(current_lat, 6),
                "lon": round(current_lon, 6),
                "alt": round(current_alt, 1),
                "speed": round(self.speed_kmh, 1),
                "battery": round(self.battery, 1),
                "flight_mode": self.flight_mode,
                "is_deviant": self.is_deviant,
                "distance_from_center_km": round(self.current_radius_km, 3),
            }
