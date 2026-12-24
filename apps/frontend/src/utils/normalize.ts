import type { FleetStats, TrackPoint, UAVRecord, UAVStatus } from "../types/uav";

export function asFiniteNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

export function isValidCoord(lat: unknown, lon: unknown): boolean {
  const a = asFiniteNumber(lat);
  const b = asFiniteNumber(lon);
  return a !== null && b !== null && a >= -90 && a <= 90 && b >= -180 && b <= 180;
}

export function normalizeUavs(
  payload: unknown,
  nowSec: number = Date.now() / 1000,
  staleAfterSec = 15,
): UAVRecord[] {
  if (!payload || typeof payload !== "object" || !Array.isArray((payload as { uavs?: unknown }).uavs)) {
    throw new Error("API /api/uavs phải trả về đối tượng chứa danh sách 'uavs'");
  }
  const rawList = (payload as { uavs: unknown[] }).uavs;
  const records: UAVRecord[] = [];

  for (const item of rawList) {
    if (!item || typeof item !== "object") continue;
    const raw = item as Record<string, unknown>;
    if (!isValidCoord(raw.lat, raw.lon)) continue;
    const uid = String(raw.uav_id ?? "").trim();
    if (!uid) continue;

    const ts = asFiniteNumber(raw.timestamp);
    const age = ts === null ? null : Math.max(0, nowSec - ts);
    const fresh = age !== null && age <= staleAfterSec;

    const rawStatus = String(raw.status ?? "UNKNOWN").toUpperCase();
    const validStatus: UAVStatus =
      rawStatus === "SAFE" || rawStatus === "NORMAL"
        ? "NORMAL"
        : rawStatus === "WARNING_OFF_TRACK"
          ? "WARNING_OFF_TRACK"
          : "UNKNOWN";
    const effectiveStatus: UAVStatus = fresh ? validStatus : "STALE";

    const ackRaw = raw.last_ack_status ?? raw.ack_status;
    const cmdRaw = raw.last_command;
    const cmdIdRaw = raw.last_command_id;

    records.push({
      uav_id: uid,
      lat: Number(raw.lat),
      lon: Number(raw.lon),
      alt: asFiniteNumber(raw.alt),
      speed: asFiniteNumber(raw.speed),
      battery: asFiniteNumber(raw.battery),
      timestamp: ts,
      distance_km: asFiniteNumber(raw.distance_km),
      flight_mode: String(raw.flight_mode ?? "ORBIT").trim().toUpperCase() || "ORBIT",
      ack_status: ackRaw ? String(ackRaw).trim().toUpperCase() : null,
      last_command: cmdRaw ? String(cmdRaw).trim().toUpperCase() : null,
      last_command_id: cmdIdRaw ? String(cmdIdRaw).trim() : null,
      raw_status: validStatus,
      status: effectiveStatus,
      fresh,
      age,
    });
  }

  return records.sort((a, b) => a.uav_id.localeCompare(b.uav_id));
}

export function normalizePoints(payload: unknown): TrackPoint[] {
  let rawPoints: unknown[] = [];
  if (Array.isArray(payload)) {
    rawPoints = payload;
  } else if (payload && typeof payload === "object") {
    const obj = payload as Record<string, unknown>;
    if (Array.isArray(obj.points)) rawPoints = obj.points;
    else if (Array.isArray(obj.path)) rawPoints = obj.path;
  }

  const result: TrackPoint[] = [];
  for (const item of rawPoints) {
    if (!item || typeof item !== "object") continue;
    const raw = item as Record<string, unknown>;
    if (!isValidCoord(raw.lat, raw.lon)) continue;
    result.push({
      uav_id: raw.uav_id ? String(raw.uav_id) : undefined,
      lat: Number(raw.lat),
      lon: Number(raw.lon),
      alt: asFiniteNumber(raw.alt),
      speed: asFiniteNumber(raw.speed),
      battery: asFiniteNumber(raw.battery),
      timestamp: asFiniteNumber(raw.timestamp),
      distance_km: asFiniteNumber(raw.distance_km),
      status: raw.status ? String(raw.status) : undefined,
    });
  }
  return result;
}

export function computeFleetStats(uavs: UAVRecord[]): FleetStats {
  const fresh = uavs.filter((u) => u.fresh);
  return {
    total: fresh.length,
    normal: fresh.filter((u) => u.status === "NORMAL").length,
    warning: fresh.filter((u) => u.status === "WARNING_OFF_TRACK").length,
    stale: uavs.length - fresh.length,
  };
}
