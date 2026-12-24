import { useCallback, useEffect, useRef, useState } from "react";
import { fetchFleet } from "../api/client";
import { getRuntimeConfig } from "../config";
import type { TrackPoint, UAVRecord } from "../types/uav";
import { playWarningBeep } from "../utils/audio";
import { normalizePoints, normalizeUavs } from "../utils/normalize";

export interface FleetPollingState {
  uavs: UAVRecord[];
  tracks: Record<string, TrackPoint[]>;
  error: string | null;
  loading: boolean;
  lastUpdated: number | null;
  refreshNow: () => void;
}

export function useFleetPolling(
  autoRefresh: boolean,
  intervalSec: number,
  includePaths: boolean,
  warningAudio: boolean,
): FleetPollingState {
  const [uavs, setUavs] = useState<UAVRecord[]>([]);
  const [tracks, setTracks] = useState<Record<string, TrackPoint[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);
  const prevWarnIdsRef = useRef<Set<string>>(new Set());

  const load = useCallback(async () => {
    try {
      const cfg = getRuntimeConfig();
      const payload = await fetchFleet(includePaths);
      const normalized = normalizeUavs(payload, Date.now() / 1000, cfg.staleAfterSeconds);
      const nextTracks: Record<string, TrackPoint[]> = {};
      if (includePaths && payload.paths && typeof payload.paths === "object") {
        for (const u of normalized) {
          nextTracks[u.uav_id] = normalizePoints(payload.paths[u.uav_id] ?? []);
        }
      }

      const warnIds = normalized.filter((u) => u.status === "WARNING_OFF_TRACK").map((u) => u.uav_id);
      if (warningAudio && warnIds.some((id) => !prevWarnIdsRef.current.has(id))) {
        playWarningBeep();
      }
      prevWarnIdsRef.current = new Set(warnIds);

      setUavs(normalized);
      setTracks(nextTracks);
      setError(null);
      setLastUpdated(Date.now());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không kết nối được Backend");
    } finally {
      setLoading(false);
    }
  }, [includePaths, warningAudio]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, intervalSec * 1000);
    return () => clearInterval(id);
  }, [autoRefresh, intervalSec, load]);

  return { uavs, tracks, error, loading, lastUpdated, refreshNow: () => void load() };
}
